// SPDX-License-Identifier: GPL-2.0-only
//! foundry_objcheck: reads an x86-64 ELF object the way cycle/pilot/audit.py does, without
//! running objdump, nm or readelf and without matching their text output.
//!
//! Independent ELF evidence for Foundry Lab. Standard library only.
//!   rustc --edition=2021 -O foundry_objcheck.rs -o foundry_objcheck
//!   foundry_objcheck <object.o> <name[,name...]> [<vmlinux>]
//!
//! With two arguments it reproduces the prelink records of audit.py (verify_obj with linked=False).
//! With a third it reproduces the linked records (linked=True): it patches each allowed relocation
//! from the image and requires the function bytes in the image to match.
//! It also applies the two symbol checks of audit.py: the exported names and the undefined names.
//! It does NOT disassemble, so the forbidden-instruction check stays with audit.py.
//!
//! Output: one JSON object on stdout, exit 0. Any failed check: one line on stderr, exit 1.
#![forbid(unsafe_code)]
use std::collections::BTreeSet;
use std::{env, fs, process};

type Res<T> = Result<T, String>;
const SHT_SYMTAB: u32 = 2;
const SHT_RELA: u32 = 4;
const SHT_NOBITS: u32 = 8;
const SHT_REL: u32 = 9;
const SHF_ALLOC: u64 = 2;
const SHF_EXECINSTR: u64 = 4;
const STT_FUNC: u8 = 2;
const STT_SECTION: u8 = 3;
const STT_FILE: u8 = 4;
const STT_GNU_IFUNC: u8 = 10;
const R_X86_64_PLT32: u32 = 4;
const R_X86_64_32S: u32 = 11;
const THUNK: &str = "__x86_return_thunk";

struct Section {
    name: String,
    kind: u32,
    flags: u64,
    addr: u64,
    offset: u64,
    size: u64,
    link: u32,
    info: u32,
    entsize: u64,
}
struct Symbol {
    name: String,
    bind: u8,
    kind: u8,
    shndx: u16,
    value: u64,
    size: u64,
}
struct Elf {
    path: String,
    data: Vec<u8>,
    sections: Vec<Section>,
    symbols: Vec<Symbol>,
}

fn slice(d: &[u8], off: u64, len: u64) -> Res<&[u8]> {
    let o = usize::try_from(off).map_err(|_| "offset too large".to_string())?;
    let l = usize::try_from(len).map_err(|_| "length too large".to_string())?;
    o.checked_add(l)
        .and_then(|end| d.get(o..end))
        .ok_or_else(|| "truncated ELF data".to_string())
}
fn u16le(d: &[u8], o: u64) -> Res<u16> {
    Ok(u16::from_le_bytes(slice(d, o, 2)?.try_into().unwrap()))
}
fn u32le(d: &[u8], o: u64) -> Res<u32> {
    Ok(u32::from_le_bytes(slice(d, o, 4)?.try_into().unwrap()))
}
fn u64le(d: &[u8], o: u64) -> Res<u64> {
    Ok(u64::from_le_bytes(slice(d, o, 8)?.try_into().unwrap()))
}
fn cstr(table: &[u8], at: u32) -> Res<String> {
    let rest = table
        .get(at as usize..)
        .ok_or("string offset outside its table")?;
    let end = rest
        .iter()
        .take(4096)
        .position(|&b| b == 0)
        .ok_or("unterminated string")?;
    String::from_utf8(rest[..end].to_vec()).map_err(|_| "name is not UTF-8".to_string())
}

impl Elf {
    fn open(path: &str, linked: bool) -> Res<Elf> {
        let limit = if linked { 256 << 20 } else { 4 << 20 };
        let info = fs::metadata(path).map_err(|e| format!("cannot inspect {path}: {e}"))?;
        if !info.is_file() || info.len() > limit {
            return Err("input exceeds pilot limits".into());
        }
        let data = fs::read(path).map_err(|e| format!("cannot read {path}: {e}"))?;
        if data.get(..4) != Some(&b"\x7fELF"[..]) || data.get(4) != Some(&2) || data.get(5) != Some(&1) {
            return Err(format!("{path} is not a little-endian ELF64 file"));
        }
        if u16le(&data, 18)? != 62 {
            return Err(format!("{path} is not x86-64"));
        }
        if u16le(&data, 16)? != if linked { 2 } else { 1 }
            || data[6] != 1
            || u32le(&data, 20)? != 1
            || u16le(&data, 52)? != 64
        {
            return Err(format!("unexpected ELF type or version in {path}"));
        }
        let shoff = u64le(&data, 40)?;
        if u16le(&data, 58)? != 64 || shoff == 0 {
            return Err(format!("{path} has no usable section table"));
        }
        let header = |i: u64| -> Res<(u32, Section)> {
            let b = shoff
                .checked_add(i.checked_mul(64).ok_or("section index")?)
                .ok_or("section offset")?;
            slice(&data, b, 64)?;
            Ok((
                u32le(&data, b)?,
                Section {
                    name: String::new(),
                    kind: u32le(&data, b + 4)?,
                    flags: u64le(&data, b + 8)?,
                    addr: u64le(&data, b + 16)?,
                    offset: u64le(&data, b + 24)?,
                    size: u64le(&data, b + 32)?,
                    link: u32le(&data, b + 40)?,
                    info: u32le(&data, b + 44)?,
                    entsize: u64le(&data, b + 56)?,
                },
            ))
        };
        let first = header(0)?.1;
        let count = match u16le(&data, 60)? {
            0 => first.size,
            n => n as u64,
        }; // extended numbering
        let names_at = match u16le(&data, 62)? {
            0xffff => first.link as u64,
            n => n as u64,
        };
        if count == 0 || count >= 0xff00 || names_at >= count {
            return Err(format!("{path} has an unusable section table"));
        }
        let mut raw = Vec::new();
        for i in 0..count {
            raw.push(header(i)?);
        }
        let strtab = {
            let s = &raw[names_at as usize].1;
            if s.kind != 3 {
                return Err("section names are not strings".into());
            }
            slice(&data, s.offset, s.size)?.to_vec()
        };
        let mut sections = Vec::new();
        for (name_at, mut s) in raw {
            s.name = cstr(&strtab, name_at)?;
            sections.push(s);
        }
        let tables: Vec<usize> = (0..sections.len())
            .filter(|&i| sections[i].kind == SHT_SYMTAB)
            .collect();
        if tables.len() != 1 {
            return Err(format!("{path} needs exactly one symbol table"));
        }
        let t = &sections[tables[0]];
        if t.size / 24 > 1_000_000 {
            return Err("symbol table exceeds pilot limits".into());
        }
        if !linked {
            for s in &sections {
                if s.kind == SHT_REL
                    || (s.kind == SHT_RELA
                        && (s.link as usize != tables[0] || s.info == 0 || s.info as usize >= sections.len()))
                {
                    return Err(format!("unsupported relocation table {}", s.name));
                }
            }
        }
        if t.entsize != 24 || t.size % 24 != 0 {
            return Err(format!("{path} has an unusable symbol table"));
        }
        let names = {
            let s = sections.get(t.link as usize).ok_or("symbol names missing")?;
            if s.kind != 3 {
                return Err("symbol names are not strings".into());
            }
            slice(&data, s.offset, s.size)?.to_vec()
        };
        let mut symbols = Vec::new();
        let mut budget = 64usize << 20;
        for e in slice(&data, t.offset, t.size)?.chunks_exact(24) {
            let name = cstr(&names, u32le(e, 0)?)?;
            budget = budget
                .checked_sub(name.len())
                .ok_or("symbol names exceed pilot limits")?;
            let index = u16le(e, 6)?;
            if index == 0xffff || (index < 0xff00 && index as usize >= sections.len()) {
                return Err("unsupported symbol section index".into());
            }
            symbols.push(Symbol {
                name,
                bind: e[4] >> 4,
                kind: e[4] & 15,
                shndx: index,
                value: u64le(e, 8)?,
                size: u64le(e, 16)?,
            });
        }
        Ok(Elf {
            path: path.to_string(),
            data,
            sections,
            symbols,
        })
    }
    fn contents(&self, index: usize) -> Res<&[u8]> {
        let s = self
            .sections
            .get(index)
            .ok_or("section index outside the table")?;
        if s.kind == SHT_NOBITS {
            return Err(format!("section {} has no file contents", s.name));
        }
        slice(&self.data, s.offset, s.size)
    }
    fn home(&self, sym: &Symbol) -> Res<usize> {
        if sym.shndx == 0 || sym.shndx >= 0xff00 {
            return Err(format!(
                "{} symbol {} has no ordinary section",
                self.path, sym.name
            ));
        }
        Ok(sym.shndx as usize)
    }
    /// The name objdump -r prints for a relocation target.
    fn shown(&self, sym: &Symbol) -> Res<String> {
        if sym.kind == STT_SECTION {
            Ok(self
                .sections
                .get(self.home(sym)?)
                .ok_or("section symbol")?
                .name
                .clone())
        } else {
            Ok(sym.name.clone())
        }
    }
    /// Like `nm -n -S` rows of type T or t: a sized symbol in a code section. Exactly one.
    fn code_symbol(&self, name: &str, need_func: bool) -> Res<&Symbol> {
        let hits: Vec<&Symbol> = self
            .symbols
            .iter()
            .filter(|s| {
                s.name == name
                    && s.size > 0
                    && s.bind <= 1
                    && s.shndx != 0
                    && s.shndx < 0xff00
                    && ![STT_SECTION, STT_FILE, STT_GNU_IFUNC].contains(&s.kind)
                    && (!need_func || s.kind == STT_FUNC)
                    && self.sections.get(s.shndx as usize).is_some_and(|x| {
                        x.flags & (SHF_EXECINSTR | SHF_ALLOC) == SHF_EXECINSTR | SHF_ALLOC
                            && x.kind != SHT_NOBITS
                    })
            })
            .collect();
        if hits.len() != 1 {
            return Err(format!("{} {} missing or ambiguous", self.path, name));
        }
        Ok(hits[0])
    }
    /// The bytes at a virtual address of a linked image (audit.py `at`).
    fn at(&self, addr: u64, size: u64) -> Res<&[u8]> {
        for (i, s) in self.sections.iter().enumerate() {
            let end = addr.checked_add(size).ok_or("address overflow")?;
            if s.flags & SHF_ALLOC != 0
                && s.kind != SHT_NOBITS
                && s.addr <= addr
                && end <= s.addr.saturating_add(s.size)
            {
                return slice(self.contents(i)?, addr - s.addr, size);
            }
        }
        Err("address outside image".to_string())
    }
    fn exports(&self) -> Vec<String> {
        // nm -g --defined-only, minus __pfx_ (audit.py:145)
        let mut v: Vec<String> = self
            .symbols
            .iter()
            .filter(|s| {
                [1u8, 2, 10].contains(&s.bind)
                    && s.shndx != 0
                    && !s.name.is_empty()
                    && !s.name.starts_with("__pfx_")
            })
            .map(|s| s.name.clone())
            .collect();
        v.sort();
        v
    }
    fn undefined(&self) -> BTreeSet<String> {
        // nm -u (audit.py:147)
        self.symbols
            .iter()
            .skip(1)
            .filter(|s| s.shndx == 0 && !s.name.is_empty())
            .map(|s| s.name.clone())
            .collect()
    }
}

fn kind_name(kind: u32) -> String {
    match kind {
        1 => "R_X86_64_64".into(),
        2 => "R_X86_64_PC32".into(),
        4 => "R_X86_64_PLT32".into(),
        9 => "R_X86_64_GOTPCREL".into(),
        10 => "R_X86_64_32".into(),
        11 => "R_X86_64_32S".into(),
        24 => "R_X86_64_PC64".into(),
        41 => "R_X86_64_GOTPCRELX".into(),
        42 => "R_X86_64_REX_GOTPCRELX".into(),
        n => format!("R_X86_64_{n}"),
    }
}

/// audit.py verify_obj, lines 45-84 at 9d62a2f, on parsed structures.
struct Function {
    name: String,
    original_sha256: String,
    size: u64,
    relocations: Vec<(i128, String, String)>,
    linked: Option<(u64, String)>,
}
impl Function {
    fn json(&self) -> String {
        let rels = self
            .relocations
            .iter()
            .map(|(i, k, v)| format!("[{i},{},{}]", json(k), json(v)))
            .collect::<Vec<_>>()
            .join(",");
        let tail = match &self.linked {
            None => String::new(),
            Some((a, h)) => format!(r#","address":"{a:#x}","linked_sha256":"{h}""#),
        };
        format!(
            r#"{{"name":{},"original_sha256":"{}","relocations":[{}],"size":{}{}}}"#,
            json(&self.name),
            self.original_sha256,
            rels,
            self.size,
            tail
        )
    }
}
struct Record {
    exports: Vec<String>,
    functions: Vec<Function>,
    object_sha256: String,
    undefined: BTreeSet<String>,
}
impl Record {
    fn json(&self) -> String {
        format!(
            r#"{{"exports":[{}],"functions":[{}],"object_sha256":"{}","undefined":[{}]}}"#,
            self.exports.iter().map(|s| json(s)).collect::<Vec<_>>().join(","),
            self.functions
                .iter()
                .map(Function::json)
                .collect::<Vec<_>>()
                .join(","),
            self.object_sha256,
            self.undefined
                .iter()
                .map(|s| json(s))
                .collect::<Vec<_>>()
                .join(",")
        )
    }
}
fn function(obj: &Elf, name: &str, image: Option<&Elf>) -> Res<Function> {
    let sym = obj.code_symbol(name, true)?;
    let home = obj.home(sym)?;
    let (off, size) = (sym.value, sym.size);
    if obj.sections[home].addr != 0
        || obj
            .sections
            .iter()
            .filter(|s| s.name == obj.sections[home].name)
            .count()
            != 1
    {
        return Err("ambiguous function section".into());
    }
    let mut raw = slice(obj.contents(home)?, off, size)
        .map_err(|_| format!("{name} object length"))?
        .to_vec();
    let linked = match image {
        Some(img) => {
            let t = img.code_symbol(name, false)?;
            if t.size != size {
                return Err(format!("{name} length"));
            }
            Some((t.value, img.at(t.value, t.size)?.to_vec()))
        }
        None => None,
    };
    let before = sha256(&raw);
    let mut used: BTreeSet<i128> = BTreeSet::new();
    let mut resolved: Vec<(i128, String, String)> = Vec::new();
    for (ri, rs) in obj.sections.iter().enumerate() {
        if rs.info as usize != home || (rs.kind != SHT_RELA && rs.kind != SHT_REL) {
            continue;
        }
        if rs.kind == SHT_REL || rs.entsize != 24 || rs.size % 24 != 0 {
            return Err(format!("unsupported relocation table {}", rs.name));
        }
        for e in obj.contents(ri)?.chunks_exact(24) {
            let (r_offset, info, addend) = (u64le(e, 0)?, u64le(e, 8)?, u64le(e, 16)? as i64);
            let i = r_offset as i128 - off as i128;
            if i >= size as i128 || i + 4 <= 0 {
                continue;
            }
            if (i..i + 4).any(|b| used.contains(&b)) {
                return Err("overlapping relocations".to_string());
            }
            used.extend(i..i + 4);
            if i < 0 || i > size as i128 - 4 || raw[i as usize..i as usize + 4] != [0u8; 4] {
                return Err("relocation bounds or contents".to_string());
            }
            let at = i as usize;
            let kind = (info & 0xffff_ffff) as u32;
            let target = obj
                .symbols
                .get((info >> 32) as usize)
                .ok_or("relocation symbol outside the table")?;
            let shown = obj.shown(target)?;
            let value = match addend {
                0 => shown.clone(),
                a if a > 0 => format!("{shown}+0x{a:016x}"),
                a => format!("{shown}-0x{:016x}", a.unsigned_abs()),
            };
            if kind == R_X86_64_PLT32 && shown == THUNK && target.shndx == 0 && addend == -4 {
                if let (Some(img), Some((address, _))) = (image, &linked) {
                    let thunk = img.code_symbol(THUNK, false)?.value;
                    let reach = thunk as i128 - (*address as i128 + i + 4);
                    let field = i32::try_from(reach).map_err(|_| "return thunk out of reach".to_string())?;
                    raw[at..at + 4].copy_from_slice(&field.to_le_bytes());
                }
            } else if kind == R_X86_64_32S && value.starts_with(".rodata") {
                let label = value.split('+').next().unwrap_or("");
                let table_at = obj.home(target)?;
                if target.kind != STT_SECTION
                    || addend < 0
                    || obj.sections[table_at].name != label
                    || obj.sections.iter().filter(|s| s.name == label).count() != 1
                    || addend as usize >= obj.contents(table_at)?.len()
                {
                    return Err(format!("missing object table {label}"));
                }
                if let (Some(img), Some((_, code))) = (image, &linked) {
                    let seen = i32::from_le_bytes(code[at..at + 4].try_into().unwrap()) as i64 as u64;
                    let base = seen.wrapping_sub(if addend > 0 { addend as u64 } else { 0 });
                    let ro_at = img
                        .sections
                        .iter()
                        .rposition(|s| s.name == ".rodata")
                        .ok_or("image has no .rodata")?;
                    let (ro, table) = (img.contents(ro_at)?, obj.contents(table_at)?);
                    let start =
                        usize::try_from(base.wrapping_sub(img.sections[ro_at].addr)).unwrap_or(usize::MAX);
                    let same = !table.is_empty()
                        && start < ro.len()
                        && start.checked_add(table.len()).and_then(|end| ro.get(start..end)) == Some(table);
                    if !same {
                        return Err("square-root table mismatch".to_string());
                    }
                    raw[at..at + 4].copy_from_slice(&code[at..at + 4]);
                }
            } else {
                return Err(format!(
                    "unrecognized relocation {r_offset:016x} {} {value}",
                    kind_name(kind)
                ));
            }
            resolved.push((i, kind_name(kind), value));
        }
    }
    if !resolved.iter().any(|r| r.1 == "R_X86_64_PLT32") {
        return Err(format!("return mitigation {name}"));
    }
    let linked = match linked {
        None => None,
        Some((addr, code)) => {
            if raw != code {
                return Err(format!("{name} opcode mismatch"));
            }
            Some((addr, sha256(&code)))
        }
    };
    Ok(Function {
        name: name.into(),
        original_sha256: before,
        size,
        relocations: resolved,
        linked,
    })
}

fn json(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn sha256(data: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ];
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ];
    let mut msg = data.to_vec();
    msg.push(0x80);
    while msg.len() % 64 != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&(data.len() as u64).wrapping_mul(8).to_be_bytes());
    for block in msg.chunks_exact(64) {
        let mut w = [0u32; 64];
        for (i, b) in block.chunks_exact(4).enumerate() {
            w[i] = u32::from_be_bytes([b[0], b[1], b[2], b[3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let mut v = h;
        for i in 0..64 {
            let s1 = v[4].rotate_right(6) ^ v[4].rotate_right(11) ^ v[4].rotate_right(25);
            let ch = (v[4] & v[5]) ^ (!v[4] & v[6]);
            let t1 = v[7]
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = v[0].rotate_right(2) ^ v[0].rotate_right(13) ^ v[0].rotate_right(22);
            let maj = (v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]);
            v = [
                t1.wrapping_add(s0.wrapping_add(maj)),
                v[0],
                v[1],
                v[2],
                v[3].wrapping_add(t1),
                v[4],
                v[5],
                v[6],
            ];
        }
        for (x, y) in h.iter_mut().zip(v) {
            *x = x.wrapping_add(y);
        }
    }
    h.iter().map(|x| format!("{x:08x}")).collect()
}

fn run(args: &[String]) -> Res<String> {
    if args.len() < 2 || args.len() > 3 {
        return Err("usage: foundry_objcheck <object.o> <name[,name...]> [<vmlinux>]".to_string());
    }
    let obj = Elf::open(&args[0], false)?;
    let image = match args.get(2) {
        Some(p) => Some(Elf::open(p, true)?),
        None => None,
    };
    let mut names: Vec<&str> = args[1].split(',').collect();
    let exports = obj.exports();
    let mut wanted: Vec<String> = names.iter().map(|s| s.to_string()).collect();
    wanted.sort();
    if exports != wanted {
        return Err(format!(
            "{} expected exports {wanted:?}, got {exports:?}",
            obj.path
        ));
    }
    let undefined = obj.undefined();
    if undefined.iter().map(String::as_str).collect::<Vec<_>>() != [THUNK] {
        return Err(format!("{} expected only {THUNK}, got {undefined:?}", obj.path));
    }
    let mut records = Vec::new();
    for name in names.drain(..) {
        records.push(function(&obj, name, image.as_ref())?);
    }
    Ok(Record {
        exports,
        functions: records,
        object_sha256: sha256(&obj.data),
        undefined,
    }
    .json())
}

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    match run(&args) {
        Ok(text) => println!("{text}"),
        Err(why) => {
            eprintln!(
                "HOLD · object check · {}",
                why.split_whitespace()
                    .collect::<Vec<_>>()
                    .join(" ")
                    .chars()
                    .take(240)
                    .collect::<String>()
            );
            process::exit(1);
        }
    }
}
