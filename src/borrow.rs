// SPDX-License-Identifier: GPL-2.0-only
//! Replace a narrow class of read-only C pointer walks by safe byte slices.
//! A Rust-only interface is intentional: C callers cannot prove a borrow.
mod configured;
mod elf;
use crate::{
    c2rust, convert,
    lower::{children, field},
    parent, sha,
};
use anyhow::{Context, Result, bail, ensure};
use quote::{ToTokens, quote};
use rustix::fs::{CWD, RenameFlags, renameat_with};
use serde_json::{Value as Node, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
    process::Command,
};
use syn::{Expr, Ident, Item, Type};

#[derive(PartialEq)]
struct Fold {
    name: Ident,
    table: Ident,
    args: [Ident; 3],
    word: &'static str,
    values: Vec<u16>,
}

fn ident(n: &Node) -> Result<Ident> {
    Ok(syn::parse_str(field(n, "name")?)?)
}

// Normalize only promotions present in the two closed unsigned recurrences.
// Resolve by Clang declaration ID; neither the symbol nor the polynomial is
// used to choose an implementation.
fn shape(n: &Node, roles: &BTreeMap<&str, &str>) -> Result<String> {
    Ok(match (field(n, "kind")?, children(n)) {
        ("DeclRefExpr", []) => roles
            .get(field(&n["referencedDecl"], "id")?)
            .context("unexpected reference")?
            .to_string(),
        ("IntegerLiteral", []) if n["type"]["qualType"] == "int" => field(n, "value")?.to_owned(),
        ("ImplicitCastExpr", [x])
            if matches!(
                n["castKind"].as_str(),
                Some("IntegralCast" | "LValueToRValue" | "ArrayToPointerDecay")
            ) =>
        {
            shape(x, roles)?
        }
        ("ParenExpr" | "ReturnStmt", [x]) => shape(x, roles)?,
        ("UnaryOperator", [x]) if n["opcode"] == "*" || n["isPostfix"] == true => {
            format!("{}({})", field(n, "opcode")?, shape(x, roles)?)
        }
        ("BinaryOperator", [l, r]) => format!(
            "{}({},{})",
            field(n, "opcode")?,
            shape(l, roles)?,
            shape(r, roles)?
        ),
        ("ArraySubscriptExpr", [a, i]) => format!("{}[{}]", shape(a, roles)?, shape(i, roles)?),
        _ => bail!("unrecognized operation in byte fold: {}", n["kind"]),
    })
}

fn inspect(nodes: &[Node]) -> Result<Fold> {
    let mut definitions = vec![];
    let mut aliases = BTreeMap::new();
    for n in nodes {
        if n["isImplicit"] == true {
            continue;
        }
        if n["kind"] == "TypedefDecl" {
            let t = &n["type"];
            aliases.insert(
                field(n, "name")?,
                t["desugaredQualType"]
                    .as_str()
                    .unwrap_or(field(t, "qualType")?),
            );
        } else {
            definitions.push(n);
        }
    }
    ensure!(
        aliases.get("u8") == Some(&"unsigned char")
            && aliases.get("size_t") == Some(&"unsigned long"),
        "need LP64 u8 and size_t typedefs"
    );
    let &[table, f] = definitions.as_slice() else {
        bail!("expected one table and one definition")
    };
    ensure!(
        table["kind"] == "VarDecl"
            && table["storageClass"] == "static"
            && f["kind"] == "FunctionDecl"
            && f["storageClass"].is_null()
            && f["inline"].is_null()
            && f["mangledName"] == f["name"],
        "unsupported table or linkage"
    );
    let word = match field(&table["type"], "qualType")? {
        "const u8[256]" => "u8",
        "const u16[256]" if aliases.get("u16") == Some(&"unsigned short") => "u16",
        _ => bail!("expected a private constant 256-entry unsigned table"),
    };
    let [init] = children(table) else {
        bail!("table attributes or missing initializer")
    };
    ensure!(
        init["kind"] == "InitListExpr" && children(init).len() == 256,
        "incomplete table"
    );
    let mut values = Vec::with_capacity(256);
    for n in children(init) {
        let [x] = children(n) else {
            bail!("nonliteral table entry")
        };
        ensure!(
            n["kind"] == "ImplicitCastExpr"
                && n["castKind"] == "IntegralCast"
                && x["kind"] == "IntegerLiteral",
            "nonliteral table entry"
        );
        let v = field(x, "value")?.parse::<u16>()?;
        ensure!(word == "u16" || v <= 255, "table truncation");
        values.push(v);
    }
    let [acc, ptr, len, body] = children(f) else {
        bail!("unexpected function contract")
    };
    ensure!(
        f["type"]["qualType"] == format!("{word} ({word}, const u8 *, size_t)")
            && [acc, ptr, len]
                .iter()
                .all(|p| p["kind"] == "ParmVarDecl" && children(p).is_empty())
            && body["kind"] == "CompoundStmt",
        "expected unsigned state and (const u8 *, size_t)"
    );
    let [loop_node, ret] = children(body) else {
        bail!("unexpected statements")
    };
    let [cond, step] = children(loop_node) else {
        bail!("unexpected loop")
    };
    let roles = BTreeMap::from([
        (field(acc, "id")?, "s"),
        (field(ptr, "id")?, "p"),
        (field(len, "id")?, "n"),
        (field(table, "id")?, "t"),
    ]);
    let expected = if word == "u8" {
        "=(s,t[^(s,*(++(p)))])"
    } else {
        "=(s,^(>>(s,8),t[^(&(s,255),*(++(p)))]))"
    };
    ensure!(
        loop_node["kind"] == "WhileStmt"
            && shape(cond, &roles)? == "--(n)"
            && shape(step, &roles)? == expected
            && ret["kind"] == "ReturnStmt"
            && shape(ret, &roles)? == "s",
        "loop must consume exactly one byte per iteration, without other effects"
    );
    Ok(Fold {
        name: ident(f)?,
        table: ident(table)?,
        args: [ident(acc)?, ident(ptr)?, ident(len)?],
        word,
        values,
    })
}

impl Fold {
    fn checked_table(&self, draft: syn::File) -> Result<Vec<u16>> {
        let mut aliases = BTreeMap::new();
        let mut table = None;
        let mut function = None;
        for item in draft.items {
            match item {
                Item::Type(t) => {
                    aliases.insert(t.ident.to_string(), *t.ty);
                }
                Item::Static(s) if table.is_none() && s.ident == self.table => table = Some(s),
                Item::Fn(f) if function.is_none() && f.sig.ident == self.name => function = Some(f),
                _ => bail!("unexpected item in C2Rust byte fold"),
            }
        }
        let scalar =
            |t: &Type| c2rust::scalar(t, &aliases).map(|s| s.to_token_stream().to_string());
        let table = table.context("missing C2Rust table")?;
        let Type::Array(ty) = *table.ty else {
            bail!("not a translated array")
        };
        ensure!(
            scalar(&ty.elem).as_deref() == Some(self.word)
                && ty.len.to_token_stream().to_string() == "256",
            "wrong translated table type"
        );
        let Expr::Array(init) = *table.expr else {
            bail!("not an array initializer")
        };
        let mut values = Vec::with_capacity(256);
        for item in init.elems {
            let Expr::Cast(cast) = item else {
                bail!("not a numeric cast")
            };
            let Expr::Lit(lit) = *cast.expr else {
                bail!("not a literal")
            };
            let syn::Lit::Int(int) = lit.lit else {
                bail!("not an integer")
            };
            ensure!(
                scalar(&cast.ty).as_deref() == Some(self.word),
                "unexpected table cast"
            );
            values.push(int.base10_parse::<u16>()?);
        }
        ensure!(values == self.values, "C2Rust changed the table");
        let f = function.context("missing C2Rust function")?;
        let types = f
            .sig
            .inputs
            .iter()
            .map(|p| match p {
                syn::FnArg::Typed(t) => Ok(t.ty.as_ref()),
                _ => bail!("unexpected receiver"),
            })
            .collect::<Result<Vec<_>>>()?;
        let &[state, Type::Ptr(raw), count] = types.as_slice() else {
            bail!("expected state, pointer, length")
        };
        let syn::ReturnType::Type(_, ret) = &f.sig.output else {
            bail!("no result")
        };
        ensure!(
            raw.const_token.is_some()
                && scalar(&raw.elem).as_deref() == Some("u8")
                && scalar(count).as_deref() == Some("u64")
                && scalar(state).as_deref() == Some(self.word)
                && scalar(ret).as_deref() == Some(self.word),
            "C2Rust changed the ABI"
        );
        let [s, p, n] = &self.args;
        let t = &self.table;
        let step = if self.word == "u8" {
            quote!(#t[(#s as ::core::ffi::c_int ^ *c2rust_fresh1 as ::core::ffi::c_int) as usize])
        } else {
            quote!((#s as ::core::ffi::c_int >> 8 as ::core::ffi::c_int ^
                    #t[(#s as ::core::ffi::c_int & 0xff as ::core::ffi::c_int ^
                     *c2rust_fresh1 as ::core::ffi::c_int) as usize] as ::core::ffi::c_int) as #state)
        };
        let expected = quote!({
            loop {
                let c2rust_fresh0 = #n;
                #n = #n.wrapping_sub(1);
                if c2rust_fresh0 == 0 { break; }
                let c2rust_fresh1 = #p;
                #p = #p.offset(1);
                #s = #step;
            }
            return #s;
        });
        ensure!(
            expected.to_string() == f.block.to_token_stream().to_string(),
            "C2Rust byte walk differs from checked recurrence"
        );
        Ok(values)
    }

    fn emit(&self, table: &[u16]) -> Result<String> {
        // Slicing by four distributes the recurrence over XOR. Check all
        // 65,536 input pairs rather than trusting the name of a CRC variant.
        ensure!(
            (0..256).all(|a| (0..256).all(|b| table[a ^ b] == table[a] ^ table[b])),
            "lookup table is not XOR-linear"
        );
        let mut out = String::from(
            "// SPDX-License-Identifier: GPL-2.0-only\n#![no_std]\n#![forbid(unsafe_code)]\n",
        );
        let word = self.word;
        let name = &self.name;
        let mut power = table.to_vec();
        for i in 1..=4 {
            out += &format!("static T{i}: [{word};256]={power:?};\n");
            for v in &mut power {
                *v = (*v >> 8) ^ table[(*v as u8) as usize];
            }
        }
        let (second, rem) = if word == "u8" {
            ("b", "T1[(state ^ byte) as usize]")
        } else {
            (
                "b ^ (state >> 8) as u8",
                "(state >> 8) ^ T1[((state as u8) ^ byte) as usize]",
            )
        };
        out += &format!(
            r#"
            #[inline(never)]
            pub fn {name}(mut state: {word}, bytes: &[u8]) -> {word} {{
                let (blocks, tail) = bytes.as_chunks::<4>();
                for &[a,b,c,d] in blocks {{
                    state = T4[(a ^ state as u8) as usize] ^ T3[({second}) as usize]
                        ^ T2[c as usize] ^ T1[d as usize];
                }}
                for &byte in tail {{ state = {rem}; }}
                state
            }}
        "#
        );
        Ok(out)
    }
}

/// Scheduling hint only. A matching section layout never selects an
/// algorithm or allows skipping the source, AST and object checks.
pub fn is_table_object(bytes: &[u8]) -> bool {
    use object::{Object, ObjectSection};
    let Ok(file) = object::File::parse(bytes) else {
        return false;
    };
    file.section_by_name(".modinfo").is_some()
        && file.section_by_name(".export_symbol").is_some()
        && file
            .section_by_name(".rodata")
            .is_some_and(|s| matches!(s.size(), 256 | 512))
}

pub fn run(input: &Path, out: &Path) -> Result<()> {
    ensure!(!out.try_exists()?, "destination exists");
    let full = input.extension().is_some_and(|e| e == "i");
    ensure!(
        input.is_file() && input.metadata()?.len() <= if full { 16 * 1024 * 1024 } else { 65536 },
        "missing or oversized C byte fold"
    );
    let stage = tempfile::tempdir_in(parent(out))?;
    let dir = stage.path();
    let original = fs::read_to_string(input)?;
    let (data, configured) = if full {
        let (core, fold, report) = configured::project(input, &original, dir)?;
        (core, Some((fold, report)))
    } else {
        (original.clone(), None)
    };
    ensure!(
        !data.contains('#'),
        "preprocessing directives not supported"
    );
    let unit = dir.join("fold.c");
    fs::write(&unit, &data)?;
    let fold = inspect(children(&convert::ast(&unit)?))?;
    if let Some((expected, _)) = &configured {
        ensure!(
            &fold == expected,
            "standalone fold disagrees with configured Clang tree"
        );
    }
    let (draft, audit) = c2rust::translate(dir, 0, data.as_bytes(), true)?;
    let table = fold.checked_table(draft)?;
    let code = fold.emit(&table)?;
    // rlib debug/source metadata otherwise embeds a random staging path even
    // when the implementation and its machine code are identical.
    let canonical = dir.canonicalize()?;
    let src = canonical.join("borrowed.rs");
    fs::write(&src, code)?;
    ensure!(
        Command::new("rustfmt")
            .args(["--edition", "2024"])
            .arg(&src)
            .status()?
            .success(),
        "format failed"
    );
    let flags = convert::RUST_FLAGS
        .iter()
        .copied()
        .filter(|s| *s != "--emit=obj");
    ensure!(
        Command::new("rustc")
            .args(flags)
            .arg("--remap-path-prefix")
            .arg(format!("{}=/kernel-foundry", canonical.display()))
            .args(["--crate-name=borrowed", "--emit=link,obj", "--out-dir"])
            .arg(dir)
            .arg(&src)
            .status()?
            .success(),
        "borrowed implementation did not compile"
    );
    let object = dir.join("borrowed.o");
    let names = Command::new("nm")
        .args(["--defined-only", "-g", "-P"])
        .arg(&object)
        .output()?;
    let text = String::from_utf8(names.stdout)?;
    let symbols = text
        .lines()
        .filter_map(|l| l.split_whitespace().next())
        .collect::<BTreeSet<_>>();
    ensure!(
        names.status.success() && symbols.len() == 1,
        "expected one Rust function"
    );
    convert::check_object(&object, &symbols)?;
    ensure!(
        fs::read(input)? == original.as_bytes(),
        "input changed during reconstruction"
    );
    let mut receipt = json!({"schema":1,"status":"borrowed-rust-only","promotable":false,
        "scope":"one isolated table and byte fold, no kernel ABI or linkage",
        "name":fold.name.to_string(),"word":fold.word,"input_sha256":sha(original.as_bytes()),
        "translation":audit,"xor_pairs_checked":65536,"rust_sha256":sha(&fs::read(src)?),
        "object_sha256":sha(&fs::read(object)?),"rlib_sha256":sha(&fs::read(dir.join("libborrowed.rlib"))?),
        "open":["caller ownership and lifetimes","metadata and ABI","differential and performance tests","KVM","review"]});
    if let Some((_, report)) = configured {
        ensure!(
            report["object_sha256"] == sha(&fs::read(input.with_extension("o"))?),
            "reference object changed"
        );
        receipt["configured"] = report;
    }
    fs::write(
        dir.join("borrowed.json"),
        serde_json::to_vec_pretty(&receipt)?,
    )?;
    renameat_with(CWD, dir, CWD, out, RenameFlags::NOREPLACE)?;
    println!(
        "{}: checked read-only byte fold -> &[u8], no C entry point",
        fold.name
    );
    Ok(())
}
