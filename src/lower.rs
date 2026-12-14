// SPDX-License-Identifier: GPL-2.0-only
//! A deliberately closed integer subset of Clang's typed AST. No text
//! substitutions, C fallback calls, silently discarded statements or stubs.
use anyhow::{Context, Result, bail, ensure};
use serde::Serialize;
use serde_json::Value as Node;
use std::collections::{BTreeMap, BTreeSet};

pub fn children(n: &Node) -> &[Node] {
    n["inner"].as_array().map(Vec::as_slice).unwrap_or_default()
}

pub fn field<'a>(n: &'a Node, key: &str) -> Result<&'a str> {
    n[key]
        .as_str()
        .with_context(|| format!("missing AST {key}: {}", n["kind"]))
}

fn ident(n: &Node) -> Result<&str> {
    let name = field(n, "name")?;
    ensure!(
        !name.is_empty() && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_'),
        "unsupported identifier {name:?}"
    );
    Ok(name)
}

fn integer(ty: &str) -> Result<&'static str> {
    Ok(
        match ty.trim().strip_prefix("const ").unwrap_or(ty.trim()) {
            "unsigned char" => "u8",
            // Kbuild may set -funsigned-char; a .i file alone cannot prove which.
            "signed char" => "i8",
            "unsigned short" => "u16",
            "short" => "i16",
            "unsigned int" => "u32",
            "int" => "i32",
            "unsigned long" | "unsigned long long" => "u64",
            "long" | "long long" => "i64",
            _ => bail!("unsupported x86-64 integer type: {ty}"),
        },
    )
}

fn ty(t: &Node) -> Result<&'static str> {
    integer(
        t["desugaredQualType"]
            .as_str()
            .unwrap_or(field(t, "qualType")?),
    )
}

#[derive(Serialize)]
pub struct Function {
    pub name: String,
    pub internal: bool,
    pub result: &'static str,
    pub parameters: Vec<&'static str>,
    pub calls: Vec<String>,
    pub call_abis: BTreeMap<String, Abi>,
    pub const_attribute: bool,
    pub intrinsics: Vec<String>,
}

#[derive(PartialEq, Serialize)]
pub struct Abi {
    pub result: &'static str,
    pub parameters: Vec<&'static str>,
}

// Only ordinary scalar SysV prototypes. In particular Clang puts ms_abi
// in the type spelling, not necessarily in FunctionDecl's attribute list.
fn prototype(n: &Node, aliases: &BTreeMap<String, String>) -> Result<Abi> {
    let spelling = field(&n["type"], "qualType")?;
    let (result, params) = spelling
        .strip_suffix(')')
        .and_then(|s| s.split_once('('))
        .context("missing prototype")?;
    ensure!(
        !params.is_empty() && !params.contains(['(', ')', '.']),
        "unsupported calling convention or prototype: {spelling}"
    );
    let resolve = |s: &str| {
        let t = s.trim();
        integer(aliases.get(t).map(String::as_str).unwrap_or(t))
    };
    Ok(Abi {
        result: resolve(result)?,
        parameters: if params == "void" {
            vec![]
        } else {
            params.split(',').map(resolve).collect::<Result<_>>()?
        },
    })
}

struct Body<'a> {
    locals: BTreeMap<String, String>,
    assigned: BTreeSet<String>,
    calls: Vec<String>,
    call_abis: BTreeMap<String, Abi>,
    aliases: &'a BTreeMap<String, String>,
    declarations: &'a BTreeMap<String, &'a Node>,
    intrinsics: Vec<String>,
    fls: Option<&'a str>,
}

fn mutations(n: &Node, writes: &mut BTreeSet<String>) {
    if (n["kind"] == "CompoundAssignOperator"
        || matches!(n["opcode"].as_str(), Some("=" | "++" | "--")))
        && let Some(id) = n["inner"][0]["referencedDecl"]["id"].as_str()
    {
        writes.insert(id.to_owned());
    }
    for item in children(n) {
        mutations(item, writes);
    }
}

fn binary(op: &str, a: &str, b: &str) -> Result<String> {
    Ok(match op {
        "+" => format!("({a}).wrapping_add({b})"),
        "-" => format!("({a}).wrapping_sub({b})"),
        "*" => format!("({a}).wrapping_mul({b})"),
        "<<" => format!("({a}).wrapping_shl(({b}) as u32)"),
        ">>" => format!("({a}).wrapping_shr(({b}) as u32)"),
        "&" | "|" | "^" => format!("({a}) {op} ({b})"),
        "==" | "!=" | "<" | "<=" | ">" | ">=" => format!("(({a}) {op} ({b})) as i32"),
        "&&" | "||" => format!("((({a}) != 0) {op} (({b}) != 0)) as i32"),
        _ => bail!("unsupported binary operation {op}"),
    })
}

impl Body<'_> {
    fn declare(&mut self, n: &Node) -> Result<String> {
        ensure!(
            n["storageClass"].is_null(),
            "static or nonlocal storage: {}",
            n["name"]
        );
        let id = field(n, "id")?;
        // Clang declaration identity, rather than spelling, resolves shadowing.
        let name = format!("v{}_{}", self.locals.len(), ident(n)?);
        ensure!(
            self.locals.insert(id.to_owned(), name.clone()).is_none(),
            "duplicate declaration"
        );
        let mutable = if self.assigned.contains(id) {
            "mut "
        } else {
            ""
        };
        Ok(format!("{mutable}{name}: {}", ty(&n["type"])?))
    }

    fn local(&self, n: &Node) -> Result<String> {
        ensure!(
            n["kind"] == "DeclRefExpr",
            "not a local scalar: {}",
            n["kind"]
        );
        self.locals
            .get(field(&n["referencedDecl"], "id")?)
            .cloned()
            .with_context(|| {
                format!(
                    "global or unresolved reference {}",
                    n["referencedDecl"]["name"]
                )
            })
    }

    fn call(&mut self, callee: &Node, args: &[Node], result: &str) -> Result<String> {
        let [reference] = children(callee) else {
            bail!("indirect call")
        };
        let f = &reference["referencedDecl"];
        ensure!(
            callee["kind"] == "ImplicitCastExpr"
                && callee["castKind"] == "FunctionToPointerDecay"
                && reference["kind"] == "DeclRefExpr"
                && f["kind"] == "FunctionDecl",
            "indirect or builtin call"
        );
        let name = ident(f)?;
        let abi = prototype(f, self.aliases)?;
        ensure!(
            result == abi.result
                && args
                    .iter()
                    .map(|a| ty(&a["type"]))
                    .collect::<Result<Vec<_>>>()?
                    == abi.parameters,
            "call-site ABI mismatch for {name}"
        );
        let args = args
            .iter()
            .map(|arg| self.expr(arg))
            .collect::<Result<Vec<_>>>()?;
        if name == "__fls" && f["id"].as_str().is_some_and(|id| Some(id) == self.fls) {
            let [word] = args.as_slice() else {
                bail!("bad __fls arity")
            };
            self.intrinsics
                .push("__fls: audited x86 bsr, nonzero input domain".into());
            return Ok(format!(
                "63u64.wrapping_sub(({word}).leading_zeros() as u64)"
            ));
        }
        let decl = self
            .declarations
            .get(field(f, "id")?)
            .context("unknown callee declaration")?;
        ensure!(
            decl["mangledName"] == name
                && children(decl).iter().all(|c| matches!(
                    c["kind"].as_str(),
                    Some("ParmVarDecl" | "CompoundStmt" | "ConstAttr")
                )),
            "unsupported callee linkage or attributes: {name}"
        );
        if let Some(previous) = self.call_abis.get(name) {
            ensure!(previous == &abi, "conflicting prototypes for {name}");
        }
        self.call_abis.insert(name.into(), abi);
        self.calls.push(name.to_string());
        Ok(format!("kf_{name}({})", args.join(", ")))
    }

    fn expr(&mut self, n: &Node) -> Result<String> {
        let t = ty(&n["type"])?;
        let op = n["opcode"].as_str().unwrap_or("");
        Ok(match (field(n, "kind")?, children(n)) {
            ("DeclRefExpr", []) => self.local(n)?,
            ("IntegerLiteral", []) => format!("{}{t}", field(n, "value")?.parse::<u64>()?),
            ("ParenExpr", [x]) => self.expr(x)?,
            ("ImplicitCastExpr" | "CStyleCastExpr", [x]) => {
                let v = self.expr(x)?;
                match field(n, "castKind")? {
                    "IntegralCast" => format!("({v}) as {t}"),
                    "LValueToRValue" | "NoOp" if ty(&x["type"])? == t => v,
                    cast => bail!("unsupported cast {cast}"),
                }
            }
            ("UnaryOperator", [x]) => {
                let v = self.expr(x)?;
                match op {
                    "~" => format!("!({v})"),
                    "!" => format!("(({v}) == 0) as i32"),
                    "+" => v,
                    "-" => format!("({v}).wrapping_neg()"),
                    _ => bail!("unsupported unary operation {op}"),
                }
            }
            ("BinaryOperator", [l, r]) => binary(op, &self.expr(l)?, &self.expr(r)?)?,
            ("ConditionalOperator", [c, yes, no]) => format!(
                "if {} {{ {} }} else {{ {} }}",
                self.condition(c)?,
                self.expr(yes)?,
                self.expr(no)?
            ),
            ("CallExpr", [callee, args @ ..]) => self.call(callee, args, t)?,
            (kind, _) => bail!("unsupported expression {kind}"),
        })
    }

    fn condition(&mut self, n: &Node) -> Result<String> {
        if let ("BinaryOperator", [a, b]) = (field(n, "kind")?, children(n)) {
            let op = field(n, "opcode")?;
            if matches!(op, "==" | "!=" | "<" | "<=" | ">" | ">=") {
                return Ok(format!("({}) {op} ({})", self.expr(a)?, self.expr(b)?));
            }
        }
        Ok(format!("({}) != 0", self.expr(n)?))
    }

    fn block(&mut self, n: &Node) -> Result<String> {
        let text = self.stmt(n)?;
        Ok(if n["kind"] == "CompoundStmt" {
            text
        } else {
            format!("{{ {text} }}")
        })
    }

    fn stmt(&mut self, n: &Node) -> Result<String> {
        let op = n["opcode"].as_str().unwrap_or("");
        Ok(match (field(n, "kind")?, children(n)) {
            ("CompoundStmt", parts) => {
                let mut text = String::from("{\n");
                for p in parts {
                    text += &self.stmt(p)?;
                    text.push('\n');
                }
                text + "}"
            }
            ("DeclStmt", defs) => {
                let mut text = String::new();
                for d in defs {
                    ensure!(d["kind"] == "VarDecl", "non-variable declaration");
                    let var = self.declare(d)?;
                    match children(d) {
                        [] => text += &format!("let {var};\n"),
                        [v] => text += &format!("let {var} = {};\n", self.expr(v)?),
                        _ => bail!("complex initializer or attributes"),
                    }
                }
                text
            }
            ("ReturnStmt", [x]) => format!("return {};", self.expr(x)?),
            ("IfStmt", [c, yes]) => format!("if {} {}", self.condition(c)?, self.block(yes)?),
            ("IfStmt", [c, yes, no]) => format!(
                "if {} {} else {}",
                self.condition(c)?,
                self.block(yes)?,
                self.block(no)?
            ),
            ("WhileStmt", [c, body]) => {
                format!("while {} {}", self.condition(c)?, self.block(body)?)
            }
            ("BreakStmt", []) => "break;".into(),
            ("ContinueStmt", []) => "continue;".into(),
            ("BinaryOperator", [l, r]) if op == "=" => {
                format!("{} = {};", self.local(l)?, self.expr(r)?)
            }
            ("CompoundAssignOperator", [l, r]) => {
                let name = self.local(l)?;
                let t = ty(&l["type"])?;
                let compute = ty(&n["computeLHSType"])?;
                ensure!(
                    compute == ty(&n["computeResultType"])?,
                    "inconsistent arithmetic promotion"
                );
                let lhs = if t == compute {
                    name.clone()
                } else {
                    format!("{name} as {compute}")
                };
                let v = binary(
                    op.strip_suffix('=').context("assignment opcode")?,
                    &lhs,
                    &self.expr(r)?,
                )?;
                if t == compute {
                    format!("{name} = {v};")
                } else {
                    format!("{name} = ({v}) as {t};")
                }
            }
            ("UnaryOperator", [x]) if matches!(op, "++" | "--") => {
                let name = self.local(x)?;
                let action = if op == "++" {
                    "wrapping_add"
                } else {
                    "wrapping_sub"
                };
                format!("{name} = {name}.{action}(1);")
            }
            ("CallExpr", _) => format!("{};", self.expr(n)?),
            ("NullStmt", []) => String::new(),
            (kind, _) => bail!("unsupported statement {kind} {op}"),
        })
    }
}

pub fn function(
    n: &Node,
    aliases: &BTreeMap<String, String>,
    declarations: &BTreeMap<String, &Node>,
    fls: Option<&str>,
) -> Result<(Function, String)> {
    let name = ident(n)?;
    let internal = n["storageClass"] == "static";
    ensure!(
        (internal || n["storageClass"].is_null())
            && n["mangledName"] == name
            && n["variadic"] != true
            && (internal || n["inline"] != true),
        "unsupported function linkage or variadic ABI"
    );
    let Abi { result, parameters } = prototype(n, aliases)?;
    // GNU const is an effect promise, not a calling convention. This subset
    // already rules out memory accesses and calls outside the closed graph.
    let (items, const_attribute) = match children(n) {
        [items @ .., attr] if attr["kind"] == "ConstAttr" => (items, true),
        items => (items, false),
    };
    let [params @ .., code] = items else {
        bail!("missing body")
    };
    ensure!(
        code["kind"] == "CompoundStmt",
        "unhandled function attributes or body"
    );
    let mut body = Body {
        locals: BTreeMap::new(),
        assigned: BTreeSet::new(),
        calls: vec![],
        aliases,
        declarations,
        call_abis: BTreeMap::new(),
        intrinsics: vec![],
        fls,
    };
    mutations(code, &mut body.assigned);
    ensure!(params.len() == parameters.len(), "prototype arity mismatch");
    let mut bindings = Vec::new();
    for (p, expected) in params.iter().zip(&parameters) {
        ensure!(
            p["kind"] == "ParmVarDecl" && children(p).is_empty(),
            "unsupported parameter or attribute"
        );
        ensure!(ty(&p["type"])? == *expected, "prototype type mismatch");
        bindings.push(body.declare(p)?);
    }
    let sig = if internal {
        String::new()
    } else {
        format!("#[unsafe(export_name = \"{name}\")]\npub extern \"C\" ")
    };
    let text = format!(
        "{sig}fn kf_{name}({}) -> {result} {}\n",
        bindings.join(", "),
        body.block(code)?
    );
    Ok((
        Function {
            name: name.to_owned(),
            internal,
            result,
            parameters,
            calls: body.calls,
            call_abis: body.call_abis,
            const_attribute,
            intrinsics: body.intrinsics,
        },
        text,
    ))
}
