// SPDX-License-Identifier: GPL-2.0-only
//! Reconcile the selected definitions and exact metadata with a relocatable
//! Linux object. This does not prove the semantics of its instructions.
use super::Fold;
use anyhow::{Context, Result, bail, ensure};
use object::{
    Architecture, Object, ObjectKind, ObjectSection, ObjectSymbol, RelocationFlags,
    RelocationTarget, SectionFlags, SymbolKind, elf,
};
use std::collections::{BTreeMap, BTreeSet};

pub(super) fn check(
    bytes: &[u8],
    fold: &Fold,
    class: &str,
    address: &str,
    tags: &BTreeMap<&str, String>,
) -> Result<()> {
    let file = object::File::parse(bytes)?;
    ensure!(
        file.architecture() == Architecture::X86_64
            && file.is_little_endian()
            && file.is_64()
            && file.kind() == ObjectKind::Relocatable,
        "expected x86-64 ET_REL"
    );
    let name = fold.name.to_string();
    let table = fold.table.to_string();
    let label = format!("__export_symbol_{name}");
    let mut expected = BTreeSet::from([name.as_str(), table.as_str(), label.as_str(), address]);
    expected.extend(tags.keys().copied());
    let packed: Vec<u8> = if fold.word == "u16" {
        fold.values.iter().flat_map(|v| v.to_le_bytes()).collect()
    } else {
        fold.values.iter().map(|&v| v as u8).collect()
    };
    let mut seen = BTreeSet::new();
    for section in file.sections() {
        let key = section.name()?;
        ensure!(seen.insert(key), "duplicate object section {key}");
        let SectionFlags::Elf { sh_flags } = section.flags() else {
            bail!("expected ELF")
        };
        let alloc = u64::from(elf::SHF_ALLOC);
        let exec = u64::from(elf::SHF_EXECINSTR);
        let flags = match key {
            ".text" => alloc | exec,
            ".rodata" | ".modinfo" | ".export_symbol" | ".note.gnu.property" => alloc,
            ".discard.addressable" => alloc | u64::from(elf::SHF_WRITE),
            ".data" | ".bss" if section.size() == 0 => alloc | u64::from(elf::SHF_WRITE),
            _ if sh_flags & (alloc | exec) == 0 => continue,
            _ => bail!("unexpected allocated section: {key}"),
        };
        ensure!(sh_flags == flags, "wrong flags: {key}");
        let data = section.data()?;
        let mut relocations = section.relocations();
        let relocation = match key {
            ".text" => Some((None, elf::R_X86_64_32S)),
            ".export_symbol" => {
                let mut export = [0u8; 16];
                if class == "EXPORT_SYMBOL_GPL" {
                    export[..3].copy_from_slice(b"GPL");
                }
                ensure!(data == export, "ELF export class differs");
                Some((Some(8), elf::R_X86_64_64))
            }
            ".discard.addressable" => {
                ensure!(data == [0u8; 8], "unexpected addressable metadata");
                Some((Some(0), elf::R_X86_64_64))
            }
            ".rodata" => {
                ensure!(data == packed, "ELF lookup table differs");
                None
            }
            ".modinfo" => {
                let mut records = tags.values().map(|s| s.as_bytes()).collect::<BTreeSet<_>>();
                let strings = data
                    .strip_suffix(&[0])
                    .context("missing module terminator")?;
                for record in strings.split(|&b| b == 0) {
                    ensure!(records.remove(record), "unexpected ELF module record");
                }
                ensure!(records.is_empty(), "missing ELF module record");
                None
            }
            _ => None,
        };
        if let Some((at, kind)) = relocation {
            let (off, r) = relocations.next().context("missing relocation")?;
            let RelocationTarget::Symbol(index) = r.target() else {
                bail!("expected symbolic relocation")
            };
            let target = file.symbol_by_index(index)?;
            ensure!(
                r.flags() == RelocationFlags::Elf { r_type: kind } && r.addend() == 0,
                "wrong {key} relocation type or addend"
            );
            if let Some(offset) = at {
                ensure!(
                    off == offset && target.name()? == name,
                    "wrong {key} export target"
                );
            } else {
                ensure!(
                    target.kind() == SymbolKind::Section
                        && target.address() == 0
                        && file
                            .section_by_index(
                                target.section_index().context("unknown table target")?
                            )?
                            .name()?
                            == ".rodata"
                        && off.checked_add(4).is_some_and(|end| end <= section.size()),
                    "wrong lookup relocation"
                );
            }
        }
        ensure!(relocations.next().is_none(), "unexpected {key} relocation");
    }
    for sym in file.symbols() {
        ensure!(
            !sym.is_undefined() && !sym.is_weak(),
            "unresolved or weak symbol"
        );
        if sym.is_local() && matches!(sym.kind(), SymbolKind::File | SymbolKind::Section) {
            continue;
        }
        let id = sym.name()?;
        ensure!(expected.remove(id), "unaccounted symbol: {id}");
        let section = file.section_by_index(sym.section_index().context("no defining section")?)?;
        let key = section.name()?;
        ensure!(sym.is_global() == (id == name), "wrong linkage for {id}");
        let valid = if id == name {
            key == ".text"
                && sym.kind() == SymbolKind::Text
                && sym.address() == 0
                && sym.size() > 0
                && sym.size() == section.size()
        } else if id == table {
            key == ".rodata"
                && sym.kind() == SymbolKind::Data
                && sym.address() == 0
                && sym.size() == section.size()
        } else if id == address {
            key == ".discard.addressable" && sym.address() == 0 && sym.size() == 8
        } else if id == label {
            key == ".export_symbol" && sym.address() == 0 && sym.size() == 0
        } else {
            let tag = tags.get(id).context("unknown module variable")?;
            let record = format!("{tag}\0");
            key == ".modinfo"
                && sym.size() == record.len() as u64
                && section.data_range(sym.address(), sym.size())? == Some(record.as_bytes())
        };
        ensure!(valid, "wrong section, extent or content for {id}");
    }
    ensure!(expected.is_empty(), "missing ELF symbols: {expected:?}");
    Ok(())
}
