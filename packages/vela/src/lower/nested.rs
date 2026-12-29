// A struct field may hold another struct by value. Its words follow the
// outer fields in order, so the ABI stays one flat run of registers. The
// first step admits only inner structs of numbers, bools and enums: they
// own nothing and nest nothing, so copies need no retain or release.
use super::*;

// Compute the flat layout. Err(i) names the first field of an invalid type.
pub(super) fn layout(record: &Record, records: &Records, all: &[Record]) -> Res<Result<layout::Layout, usize>> {
    if !record.fields.iter().any(|f| matches!(f.ty, Ty::Struct(_))) {
        return Ok(layout::record(&record.fields));
    }
    nested_layout(record, records, all)
}

#[cfg(vela_bootstrap)]
use super::layout::nested as nested_layout;

#[cfg(not(vela_bootstrap))]
fn nested_layout(record: &Record, records: &Records, all: &[Record]) -> Res<Result<layout::Layout, usize>> {
    let mut flat = Vec::new();
    let mut owner = Vec::new();
    for (i, field) in record.fields.iter().enumerate() {
        let Ty::Struct(name) = &field.ty else {
            flat.push(copy(field, field.pos));
            owner.push(i);
            continue;
        };
        let Some(inner) = records.get(name.as_str()).filter(|r| flat_record(r)) else {
            if !all.iter().any(|r| &r.name == name) {
                // Keep the field_type hint and fixes for a misspelled type.
                return Ok(Err(i));
            }
            return err(
                field.pos,
                "nested_record",
                format!("'{name}' cannot be nested, a nested struct holds only numbers, bools and enums"),
            );
        };
        for f in inner.fields {
            flat.push(copy(f, field.pos));
            owner.push(i);
        }
    }
    if flat.len() > 8 {
        return err(record.pos, "field_limit", "a struct and its nested fields must fit in eight words");
    }
    Ok(layout::record(&flat).map_err(|k| owner[k]))
}

#[cfg(not(vela_bootstrap))]
fn copy(f: &Param, pos: Pos) -> Param {
    Param { pos, name: f.name.clone(), ty: f.ty.clone(), mutable: f.mutable }
}

// Unmanaged and not itself nesting.
#[cfg(not(vela_bootstrap))]
fn flat_record(r: &layout::RecordInfo) -> bool {
    r.fields.iter().all(|f| !matches!(f.ty, Ty::Struct(_)))
        && (0..r.layout.words).all(|k| !r.layout.tracked(k))
}

// The first register of field `index` within its struct.
pub(super) fn offset(fields: &[Param], index: usize, records: &Records) -> usize {
    fields[..index].iter().map(|f| width(&f.ty, records)).sum()
}
