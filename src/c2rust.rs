// SPDX-License-Identifier: GPL-2.0-only
//! C2Rust is a source frontend, never the authority on completeness or safety.
//! Drafts are parsed as data. Only a reconstructed, type-checked scalar subset
//! is eligible for experimental object emission.
use crate::{
    convert::Unit,
    lower::{Function, children},
    sha,
};
use anyhow::{Context, Result, bail, ensure};
use quote::{ToTokens, quote};
use serde::Serialize;
use serde_json::Value;
use std::{
    collections::{BTreeMap, BTreeSet},
    env, fs,
    path::Path,
    process::Command,
};
use syn::{
    Expr, Item, Pat, Type, parse_quote,
    visit::{self, Visit},
    visit_mut::{self, VisitMut},
};

#[derive(Default, Serialize)]
pub struct Audit {
    tool: String,
    input_sha256: String,
    raw_sha256: String,
    raw_file: String,
    pub functions: BTreeSet<String>,
    unsafe_functions: BTreeSet<String>,
    mutable_statics: BTreeSet<String>,
    macros: Vec<String>,
    raw_pointers: usize,
    dereferences: usize,
    unsafe_blocks: usize,
    foreign_blocks: usize,
}

impl<'ast> Visit<'ast> for Audit {
    fn visit_item_fn(&mut self, f: &'ast syn::ItemFn) {
        self.functions.insert(f.sig.ident.to_string());
        if f.sig.unsafety.is_some() {
            self.unsafe_functions.insert(f.sig.ident.to_string());
        }
        visit::visit_item_fn(self, f);
    }
    fn visit_item_static(&mut self, s: &'ast syn::ItemStatic) {
        if matches!(s.mutability, syn::StaticMutability::Mut(_)) {
            self.mutable_statics.insert(s.ident.to_string());
        }
        visit::visit_item_static(self, s);
    }
    fn visit_macro(&mut self, m: &'ast syn::Macro) {
        self.macros.push(m.path.to_token_stream().to_string());
    }
    fn visit_type_ptr(&mut self, p: &'ast syn::TypePtr) {
        self.raw_pointers += 1;
        visit::visit_type_ptr(self, p);
    }
    fn visit_expr_unary(&mut self, e: &'ast syn::ExprUnary) {
        if matches!(e.op, syn::UnOp::Deref(_)) {
            self.dereferences += 1;
        }
        visit::visit_expr_unary(self, e);
    }
    fn visit_expr_unsafe(&mut self, e: &'ast syn::ExprUnsafe) {
        self.unsafe_blocks += 1;
        visit::visit_expr_unsafe(self, e);
    }
    fn visit_item_foreign_mod(&mut self, m: &'ast syn::ItemForeignMod) {
        self.foreign_blocks += 1;
        visit::visit_item_foreign_mod(self, m);
    }
}

pub fn translate(
    stage: &Path,
    index: usize,
    body: &[u8],
    standalone: bool,
) -> Result<(syn::File, Audit)> {
    let tool = env::var_os("C2RUST_TRANSPILE").unwrap_or_else(|| "c2rust-transpile".into());
    let version = Command::new(&tool)
        .arg("--version")
        .output()
        .context("need c2rust-transpile; set C2RUST_TRANSPILE to its executable")?;
    ensure!(version.status.success(), "C2Rust version probe failed");
    let tmp = tempfile::tempdir()?;
    let input = tmp.path().join("unit.c");
    fs::write(&input, body)?;
    // No compile database commands, refactor plugins, nightly downloads or
    // remote postprocessing. Parse configured text, never run the returned code.
    let mut cmd = Command::new(&tool);
    cmd.args([
        "--fail-on-error",
        "--disable-refactoring",
        "--disable-rustfmt",
        "--emit-no-std",
        "--edition",
        "2024",
    ]);
    if standalone {
        cmd.arg("--preserve-unused-functions");
    }
    let status = cmd
        .arg(&input)
        .args(["--", "-std=gnu11", "-nostdinc"])
        .status()?;
    ensure!(
        status.success(),
        "C2Rust did not translate unit {index}: {status}"
    );
    let file = input.with_extension("rs");
    ensure!(
        file.is_file() && file.metadata()?.len() <= 16 * 1024 * 1024,
        "missing or oversized C2Rust output"
    );
    let bytes = fs::read_to_string(file)?;
    let parsed = syn::parse_file(&bytes).context("invalid C2Rust draft")?;
    let mut audit = Audit {
        tool: String::from_utf8(version.stdout)?.trim().to_owned(),
        input_sha256: sha(body),
        raw_sha256: sha(bytes.as_bytes()),
        raw_file: format!("raw/{index}.rs"),
        ..Default::default()
    };
    audit.visit_file(&parsed);
    ensure!(
        !audit
            .macros
            .iter()
            .any(|m| matches!(m.as_str(), "compile_error" | "todo" | "unimplemented")),
        "draft contains an unsupported-code placeholder"
    );
    fs::create_dir_all(stage.join("raw"))?;
    fs::write(stage.join(&audit.raw_file), bytes)?;
    Ok((parsed, audit))
}

// Integer ABI on the selected x86-64 LP64 target only.
pub(crate) fn scalar(t: &Type, aliases: &BTreeMap<String, Type>) -> Option<Type> {
    let mut curr = t;
    for _ in 0..=aliases.len() {
        let Type::Path(path) = curr else { return None };
        let name = path.to_token_stream().to_string().replace(' ', "");
        if let Some(alias) = aliases.get(&name) {
            curr = alias;
            continue;
        }
        let short = name.strip_prefix("::core::ffi::").unwrap_or(&name);
        return Some(match short {
            "c_ulonglong" | "c_ulong" | "u64" => parse_quote!(u64),
            "c_uint" | "u32" => parse_quote!(u32),
            "c_ushort" | "u16" => parse_quote!(u16),
            "c_uchar" | "u8" => parse_quote!(u8),
            "c_longlong" | "c_long" | "i64" => parse_quote!(i64),
            "c_int" | "i32" => parse_quote!(i32),
            "c_short" | "i16" => parse_quote!(i16),
            "c_char" | "c_schar" | "i8" => parse_quote!(i8),
            _ => return None,
        });
    }
    None
}

fn uninitialized(n: &Value, names: &mut BTreeSet<String>) {
    if n["kind"] == "VarDecl"
        && n["init"].is_null()
        && let Some(name) = n["name"].as_str()
    {
        names.insert(name.into());
    }
    for child in children(n) {
        uninitialized(child, names);
    }
}

#[derive(Default)]
struct Writes(BTreeSet<String>);
impl<'a> Visit<'a> for Writes {
    fn visit_expr(&mut self, e: &'a Expr) {
        let lhs = match e {
            Expr::Assign(v) => Some(&v.left),
            Expr::Binary(v)
                if matches!(
                    v.op,
                    syn::BinOp::AddAssign(_)
                        | syn::BinOp::SubAssign(_)
                        | syn::BinOp::MulAssign(_)
                        | syn::BinOp::BitXorAssign(_)
                        | syn::BinOp::BitAndAssign(_)
                        | syn::BinOp::BitOrAssign(_)
                        | syn::BinOp::ShlAssign(_)
                        | syn::BinOp::ShrAssign(_)
                ) =>
            {
                Some(&v.left)
            }
            _ => None,
        };
        if let Some(lhs) = lhs {
            self.0.insert(lhs.to_token_stream().to_string());
        }
        visit::visit_expr(self, e);
    }
}

struct Rewrite<'a> {
    aliases: &'a BTreeMap<String, Type>,
    uninit: BTreeSet<String>,
    writes: Writes,
    calls: Vec<String>,
    errors: Vec<String>,
    fls: bool,
}
impl VisitMut for Rewrite<'_> {
    fn visit_type_mut(&mut self, t: &mut Type) {
        if let Some(new) = scalar(t, self.aliases) {
            *t = new;
        } else {
            self.errors
                .push(format!("non-scalar type {}", t.to_token_stream()));
        }
    }
    fn visit_pat_ident_mut(&mut self, p: &mut syn::PatIdent) {
        if !self.writes.0.contains(&p.ident.to_string()) {
            p.mutability = None;
        }
        visit_mut::visit_pat_ident_mut(self, p);
    }
    fn visit_local_mut(&mut self, l: &mut syn::Local) {
        if let Pat::Type(p) = &l.pat
            && let Pat::Ident(id) = p.pat.as_ref()
            && self.uninit.remove(&id.ident.to_string())
        {
            // C2Rust inserts synthetic zero writes. Remove them only for an
            // uninitialized C local; rustc must prove definite assignment.
            if l.init
                .as_ref()
                .is_some_and(|i| i.expr.to_token_stream().to_string() == "0")
            {
                l.init = None;
            } else {
                self.errors
                    .push(format!("unexpected initializer for {}", id.ident));
            }
        }
        visit_mut::visit_local_mut(self, l);
    }
    fn visit_expr_mut(&mut self, e: &mut Expr) {
        visit_mut::visit_expr_mut(self, e);
        match e {
            Expr::Call(c) => {
                let name = c.func.to_token_stream().to_string();
                if self.fls && name == "__fls" && c.args.len() == 1 {
                    let x = &c.args[0];
                    *e = parse_quote!(63u64.wrapping_sub((#x).leading_zeros() as u64));
                }
                self.calls.push(name);
            }
            Expr::MethodCall(m)
                if matches!(
                    m.method.to_string().as_str(),
                    "wrapping_add"
                        | "wrapping_mul"
                        | "wrapping_sub"
                        | "wrapping_neg"
                        | "wrapping_shl"
                        | "wrapping_shr"
                ) => {}
            Expr::Assign(_)
            | Expr::Binary(_)
            | Expr::Block(_)
            | Expr::Break(_)
            | Expr::Cast(_)
            | Expr::Continue(_)
            | Expr::If(_)
            | Expr::Lit(_)
            | Expr::Loop(_)
            | Expr::Paren(_)
            | Expr::Path(_)
            | Expr::Return(_)
            | Expr::Unary(_)
            | Expr::While(_) => {}
            _ => self
                .errors
                .push("unsupported expression in C2Rust body".into()),
        }
    }
    fn visit_stmt_mut(&mut self, s: &mut syn::Stmt) {
        if matches!(s, syn::Stmt::Macro(_) | syn::Stmt::Item(_)) {
            self.errors
                .push("macro or nested item in function body".into());
        }
        visit_mut::visit_stmt_mut(self, s);
    }
    fn visit_attribute_mut(&mut self, _: &mut syn::Attribute) {
        self.errors.push("unexpected nested attribute".into());
    }
}

pub fn reconstruct(
    draft: syn::File,
    unit: &Unit,
    defs: &[&Value],
    src: &str,
) -> Result<(String, BTreeMap<String, String>)> {
    let mut aliases = BTreeMap::new();
    let mut functions = BTreeMap::new();
    let fls = unit.functions.iter().any(|f| !f.intrinsics.is_empty());
    for item in draft.items {
        match item {
            Item::Type(t) => {
                aliases.insert(t.ident.to_string(), *t.ty);
            }
            Item::Fn(f) if fls && f.sig.ident == "__fls" => {}
            Item::Fn(f) => {
                ensure!(
                    functions.insert(f.sig.ident.to_string(), f).is_none(),
                    "duplicate translated function"
                );
            }
            // A header register declaration must never become writable global
            // storage. The Clang pass already rejects all references to it.
            Item::Static(s)
                if unit
                    .header_register_declarations
                    .contains(&s.ident.to_string()) => {}
            Item::Use(u)
                if fls
                    && u.tree.to_token_stream().to_string().replace(' ', "")
                        == "core::arch::asm" => {}
            Item::ForeignMod(m) if m.items.iter().all(|i| matches!(i, syn::ForeignItem::Fn(_))) => {
            }
            _ => bail!("unaccounted item in C2Rust draft; manual reconstruction required"),
        }
    }
    let mut text = String::new();
    let mut rules = BTreeMap::new();
    for (function, def) in unit.functions.iter().zip(defs) {
        let mut f = functions
            .remove(&function.name)
            .context("missing primary C2Rust body")?;
        ensure!(
            f.sig.inputs.len() == function.parameters.len()
                && f.sig.variadic.is_none()
                && f.sig.generics.params.is_empty()
                && f.sig.asyncness.is_none(),
            "translated ABI mismatch"
        );
        let mut pass = Rewrite {
            aliases: &aliases,
            uninit: BTreeSet::new(),
            writes: Writes::default(),
            calls: vec![],
            errors: vec![],
            fls,
        };
        uninitialized(def, &mut pass.uninit);
        pass.writes.visit_block(&f.block);
        // Discard generated lint exemptions and unsafe entry attributes.
        // Public ABI descriptors are regenerated from the Clang contract.
        f.attrs.clear();
        f.sig.unsafety = None;
        f.sig.abi = None;
        f.vis = if function.internal {
            syn::Visibility::Inherited
        } else {
            parse_quote!(pub)
        };
        pass.visit_item_fn_mut(&mut f);
        ensure!(
            pass.errors.is_empty() && pass.uninit.is_empty(),
            "{}: unsafe or unsupported reconstruction: {:?}, uninitialized {:?}",
            function.name,
            pass.errors,
            pass.uninit
        );
        let mut expected = function.calls.clone();
        expected.extend(function.intrinsics.iter().map(|_| "__fls".to_owned()));
        expected.sort();
        pass.calls.sort();
        ensure!(
            expected == pass.calls,
            "{}: translated call sites differ",
            function.name
        );
        let types = f
            .sig
            .inputs
            .iter()
            .map(|p| match p {
                syn::FnArg::Typed(t) => t.ty.to_token_stream().to_string(),
                _ => String::new(),
            })
            .collect::<Vec<_>>();
        let syn::ReturnType::Type(_, ret) = &f.sig.output else {
            bail!("missing return type")
        };
        ensure!(
            types == function.parameters && ret.to_token_stream().to_string() == function.result,
            "{}: input or return type changed",
            function.name
        );
        if let Some((rule, replacement)) = crate::convert::native_rule(function, def, src)? {
            rules.insert(function.name.clone(), rule.into());
            f = replacement;
        }
        text.push_str(&quote!(#[inline(always)] #f).to_string());
        text.push('\n');
    }
    ensure!(
        functions.is_empty(),
        "unaccounted C2Rust function(s): {:?}",
        functions.keys()
    );
    Ok((text, rules))
}

pub fn bridge(f: &Function, index: usize) -> String {
    let params = f
        .parameters
        .iter()
        .enumerate()
        .map(|(i, t)| format!("arg{i}: {t}"))
        .collect::<Vec<_>>()
        .join(", ");
    let args = (0..f.parameters.len())
        .map(|i| format!("arg{i}"))
        .collect::<Vec<_>>()
        .join(", ");
    format!(
        "#[unsafe(export_name = \"{0}\")]\npub extern \"C\" fn kf_export_{index}({params}) -> {1} {{ implementation::{0}({args}) }}\n",
        f.name, f.result
    )
}
