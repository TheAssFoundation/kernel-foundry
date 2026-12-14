// SPDX-License-Identifier: GPL-2.0-only
//! Consume Clang's TranslationUnitDecl.inner in order, one declaration at
//! a time. Do not assume a particular JSON indentation or trust a prefix of
//! a failed compiler's output. Only the caller chooses what to retain.
use crate::convert;
use anyhow::{Context, Result, ensure};
use serde::de::{DeserializeSeed, Deserializer, Error, IgnoredAny, MapAccess, SeqAccess, Visitor};
use serde_json::Value;
use std::{
    cell::Cell,
    fmt,
    io::{self, BufReader, Read},
    path::Path,
};

const DECL_LIMIT: usize = 12 * 1024 * 1024;
const STREAM_LIMIT: usize = 512 * 1024 * 1024;

// Account for bytes below BufReader, so even a single very large field is
// stopped while parsing. Read-ahead can add at most one 64 KiB block.
#[derive(Default)]
struct Budget {
    bytes: Cell<usize>,
    start: Cell<usize>,
}

struct Meter<'a, R>(&'a Budget, R);
impl<R: Read> Read for Meter<'_, R> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let n = self.1.read(buf)?;
        let total = self.0.bytes.get() + n;
        if total > STREAM_LIMIT || total - self.0.start.get() > DECL_LIMIT {
            return Err(io::Error::other("Clang declaration or stream too large"));
        }
        self.0.bytes.set(total);
        Ok(n)
    }
}

struct Walk<'a> {
    budget: &'a Budget,
    accept: &'a mut dyn FnMut(Value) -> Result<()>,
}

impl<'de> DeserializeSeed<'de> for &mut Walk<'_> {
    type Value = ();
    fn deserialize<D: Deserializer<'de>>(self, d: D) -> Result<(), D::Error> {
        d.deserialize_seq(self)
    }
}

impl<'de> Visitor<'de> for &mut Walk<'_> {
    type Value = ();

    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("a Clang translation unit with a declaration array")
    }

    fn visit_map<M: MapAccess<'de>>(self, mut map: M) -> Result<(), M::Error> {
        let mut kind = None;
        let mut seen = false;
        while let Some(key) = map.next_key::<String>()? {
            match key.as_str() {
                "kind" if kind.is_none() => kind = Some(map.next_value::<String>()?),
                "inner" if !seen => {
                    seen = true;
                    map.next_value_seed(&mut *self)?;
                }
                "kind" | "inner" => return Err(M::Error::custom("duplicate AST root field")),
                _ => {
                    map.next_value::<IgnoredAny>()?;
                }
            }
        }
        if kind.as_deref() != Some("TranslationUnitDecl") || !seen {
            return Err(M::Error::custom("missing translation unit or declarations"));
        }
        Ok(())
    }

    fn visit_seq<S: SeqAccess<'de>>(self, mut seq: S) -> Result<(), S::Error> {
        loop {
            self.budget.start.set(self.budget.bytes.get());
            let Some(node) = seq.next_element::<Value>()? else {
                return Ok(());
            };
            (self.accept)(node).map_err(|e| S::Error::custom(format!("{e:#}")))?;
        }
    }
}

fn parse(reader: impl Read, mut accept: impl FnMut(Value) -> Result<()>) -> Result<usize> {
    let budget = Budget::default();
    let input = BufReader::with_capacity(65536, Meter(&budget, reader));
    let mut json = serde_json::Deserializer::from_reader(input);
    json.deserialize_map(&mut Walk {
        budget: &budget,
        accept: &mut accept,
    })?;
    json.end()?;
    Ok(budget.bytes.get())
}

pub fn walk(path: &Path, accept: impl FnMut(Value) -> Result<()>) -> Result<usize> {
    let mut clang = convert::clang_ast(path)?;
    let result = parse(clang.stdout.take().context("no AST stream")?, accept);
    // parse drops the pipe before waiting, including on early rejection.
    let status = clang.wait()?;
    let bytes = result?;
    ensure!(
        status.success(),
        "Clang rejected configured input: {status}"
    );
    Ok(bytes)
}
