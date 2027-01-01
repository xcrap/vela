//! Write JSON from strings, selected fields and a whole document. Every
//! round reuses one output buffer. See README.md for the equal work rules.
use serde::de::{self, DeserializeSeed, Deserializer, IgnoredAny, MapAccess, SeqAccess, Visitor};
use serde::ser::{self, Serialize, SerializeMap, SerializeSeq, Serializer};
use serde::Deserialize;
use serde_json::value::RawValue;
use std::borrow::Cow;
use std::cell::Cell;
use std::fmt;
use std::io::Write;
use std::marker::PhantomData;

#[derive(Deserialize, serde::Serialize)]
struct Raw<'a> {
    #[serde(borrow)]
    id: &'a RawValue,
    #[serde(borrow)]
    name: &'a RawValue,
    #[serde(skip_serializing)]
    age: u64,
    #[serde(borrow)]
    score: &'a RawValue,
}

#[derive(Deserialize, serde::Serialize)]
struct Typed<'a> {
    id: u64,
    #[serde(borrow)]
    name: Cow<'a, str>,
    #[serde(skip_serializing)]
    age: u64,
    score: f64,
}

trait Age {
    fn age(&self) -> u64;
}
impl Age for Raw<'_> {
    fn age(&self) -> u64 {
        self.age
    }
}
impl Age for Typed<'_> {
    fn age(&self) -> u64 {
        self.age
    }
}

/// Write each row while reading it, without collecting the rows first.
struct Filter<'o, R>(&'o mut Vec<u8>, PhantomData<R>);

impl<'de, R: Deserialize<'de> + Serialize + Age> DeserializeSeed<'de> for Filter<'_, R> {
    type Value = ();
    fn deserialize<D: Deserializer<'de>>(self, d: D) -> Result<(), D::Error> {
        d.deserialize_seq(self)
    }
}

impl<'de, R: Deserialize<'de> + Serialize + Age> Visitor<'de> for Filter<'_, R> {
    type Value = ();
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("rows")
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut rows: A) -> Result<(), A::Error> {
        self.0.push(b'[');
        let mut first = true;
        while let Some(row) = rows.next_element::<R>()? {
            if row.age() >= 60 {
                if !first {
                    self.0.push(b',');
                }
                first = false;
                serde_json::to_writer(&mut *self.0, &row).map_err(de::Error::custom)?;
            }
        }
        self.0.push(b']');
        Ok(())
    }
}

struct Document<'o, R>(&'o mut Vec<u8>, PhantomData<R>);

impl<'de, R: Deserialize<'de> + Serialize + Age> Visitor<'de> for Document<'_, R> {
    type Value = ();
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("an object with rows")
    }
    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<(), A::Error> {
        while let Some(key) = map.next_key::<Cow<str>>()? {
            if key == "rows" {
                map.next_value_seed(Filter::<R>(self.0, PhantomData))?;
            } else {
                map.next_value::<IgnoredAny>()?;
            }
        }
        Ok(())
    }
}

fn filter<'de, R: Deserialize<'de> + Serialize + Age>(doc: &'de str, out: &mut Vec<u8>) -> serde_json::Result<()> {
    let mut d = serde_json::Deserializer::from_str(doc);
    d.deserialize_map(Document::<R>(out, PhantomData))?;
    d.end()
}

/// Feed a deserializer straight into a serializer, like serde-transcode.
struct Transcode<D>(Cell<Option<D>>);

impl<'de, D: Deserializer<'de>> Serialize for Transcode<D> {
    fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> {
        let d = self.0.take().expect("used once");
        d.deserialize_any(Copy(s)).map_err(ser::Error::custom)
    }
}

struct Copy<S>(S);

macro_rules! scalar {
    ($($visit:ident $write:ident $type:ty),*) => {$(
        fn $visit<E: de::Error>(self, v: $type) -> Result<S::Ok, E> { self.0.$write(v).map_err(E::custom) }
    )*};
}

impl<'de, S: Serializer> Visitor<'de> for Copy<S> {
    type Value = S::Ok;
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("any value")
    }
    scalar!(visit_bool serialize_bool bool, visit_i64 serialize_i64 i64, visit_u64 serialize_u64 u64,
            visit_f64 serialize_f64 f64, visit_str serialize_str &str);
    fn visit_unit<E: de::Error>(self) -> Result<S::Ok, E> {
        self.0.serialize_unit().map_err(E::custom)
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut a: A) -> Result<S::Ok, A::Error> {
        let mut s = self.0.serialize_seq(None).map_err(de::Error::custom)?;
        while a.next_element_seed(Element(&mut s))?.is_some() {}
        s.end().map_err(de::Error::custom)
    }
    fn visit_map<A: MapAccess<'de>>(self, mut a: A) -> Result<S::Ok, A::Error> {
        let mut s = self.0.serialize_map(None).map_err(de::Error::custom)?;
        while a.next_key_seed(Key(&mut s))?.is_some() {
            a.next_value_seed(Value(&mut s))?;
        }
        s.end().map_err(de::Error::custom)
    }
}

macro_rules! seed {
    ($name:ident $bound:ident $write:ident) => {
        struct $name<'a, S>(&'a mut S);
        impl<'de, S: $bound> DeserializeSeed<'de> for $name<'_, S> {
            type Value = ();
            fn deserialize<D: Deserializer<'de>>(self, d: D) -> Result<(), D::Error> {
                self.0.$write(&Transcode(Cell::new(Some(d)))).map_err(de::Error::custom)
            }
        }
    };
}
seed!(Element SerializeSeq serialize_element);
seed!(Key SerializeMap serialize_key);
seed!(Value SerializeMap serialize_value);

fn minify(doc: &str, out: &mut Vec<u8>) -> serde_json::Result<()> {
    let mut d = serde_json::Deserializer::from_str(doc);
    serde_json::to_writer(out, &Transcode(Cell::new(Some(&mut d))))?;
    d.end()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().collect();
    let (mode, rounds) = (args[1].as_str(), args[3].parse::<u64>()?);
    let doc = std::fs::read_to_string(&args[2])?;
    let strings: Vec<&str> = if mode == "quote" { doc.split_terminator('\n').collect() } else { Vec::new() };
    let mut out = Vec::new();
    for _ in 0..rounds {
        out.clear();
        match mode {
            "quote" => serde_json::to_writer(&mut out, &strings)?,
            "filter" => filter::<Raw>(&doc, &mut out)?,
            "filter-typed" => filter::<Typed>(&doc, &mut out)?,
            "minify" => minify(&doc, &mut out)?,
            _ => return Err("unknown mode".into()),
        }
    }
    out.push(b'\n');
    std::io::stdout().write_all(&out)?;
    Ok(())
}
