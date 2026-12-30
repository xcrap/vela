// Stream the complete document via serde's visitor interface. No DOM.
use serde::de::{DeserializeSeed, Deserializer, MapAccess, SeqAccess, Visitor};
use std::fmt;
use std::num::Wrapping;

#[derive(Default)]
struct Stats {
    objects: u64,
    arrays: u64,
    keys: u64,
    strings: u64,
    numbers: u64,
    trues: u64,
    falses: u64,
    nulls: u64,
    key_bytes: u64,
    str_bytes: u64,
    key_hash: Wrapping<u64>,
    str_hash: Wrapping<u64>,
    num_bits: Wrapping<u64>,
}

fn hash(s: &str) -> Wrapping<u64> {
    Wrapping(s.bytes().fold(14695981039346656037u64, |h, b| {
        (h ^ u64::from(b)).wrapping_mul(1099511628211)
    }))
}

struct Key<'s>(&'s mut Stats);

impl<'de> DeserializeSeed<'de> for Key<'_> {
    type Value = ();
    fn deserialize<D: Deserializer<'de>>(self, deserializer: D) -> Result<(), D::Error> {
        deserializer.deserialize_str(self)
    }
}

impl<'de> Visitor<'de> for Key<'_> {
    type Value = ();
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("object key")
    }
    fn visit_str<E>(self, s: &str) -> Result<(), E> {
        self.0.keys += 1;
        self.0.key_bytes += s.len() as u64;
        self.0.key_hash += hash(s);
        Ok(())
    }
}

impl<'de> DeserializeSeed<'de> for &mut Stats {
    type Value = ();
    fn deserialize<D: Deserializer<'de>>(self, deserializer: D) -> Result<(), D::Error> {
        deserializer.deserialize_any(self)
    }
}

impl<'de> Visitor<'de> for &mut Stats {
    type Value = ();
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("JSON value")
    }
    fn visit_unit<E>(self) -> Result<(), E> {
        self.nulls += 1;
        Ok(())
    }
    fn visit_bool<E>(self, v: bool) -> Result<(), E> {
        self.trues += u64::from(v);
        self.falses += u64::from(!v);
        Ok(())
    }
    fn visit_str<E>(self, s: &str) -> Result<(), E> {
        self.strings += 1;
        self.str_bytes += s.len() as u64;
        self.str_hash += hash(s);
        Ok(())
    }
    fn visit_u64<E: serde::de::Error>(self, n: u64) -> Result<(), E> {
        self.visit_f64(n as f64)
    }
    fn visit_i64<E: serde::de::Error>(self, n: i64) -> Result<(), E> {
        self.visit_f64(n as f64)
    }
    fn visit_f64<E>(self, n: f64) -> Result<(), E> {
        self.numbers += 1;
        self.num_bits += Wrapping(n.to_bits());
        Ok(())
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut a: A) -> Result<(), A::Error> {
        self.arrays += 1;
        while a.next_element_seed(&mut *self)?.is_some() {}
        Ok(())
    }
    fn visit_map<A: MapAccess<'de>>(self, mut m: A) -> Result<(), A::Error> {
        self.objects += 1;
        while m.next_key_seed(Key(self))?.is_some() {
            m.next_value_seed(&mut *self)?;
        }
        Ok(())
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args().collect();
    let data = std::fs::read(&args[1])?;
    let count = args[2].parse::<u64>()?;
    assert!(count > 0);
    let mut st = Stats::default();
    for _ in 0..count {
        let mut de = serde_json::Deserializer::from_slice(&data);
        (&mut st).deserialize(&mut de)?;
        de.end()?;
    }
    println!(
        "iters={} objs={} arrs={} keys={} strs={} nums={} trues={} falses={} nulls={} key_bytes={} str_bytes={} key_hash={:016x} str_hash={:016x} num_bits_sum={:016x}",
        count, st.objects, st.arrays, st.keys, st.strings, st.numbers,
        st.trues, st.falses, st.nulls, st.key_bytes, st.str_bytes, st.key_hash.0, st.str_hash.0, st.num_bits.0
    );
    Ok(())
}
