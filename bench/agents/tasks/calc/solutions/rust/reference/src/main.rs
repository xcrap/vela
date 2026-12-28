use std::process::ExitCode;

struct Parser<'a> {
    source: &'a [u8],
    at: usize,
}

impl Parser<'_> {
    /// The next byte that is not a space, without consuming it.
    fn peek(&mut self) -> Option<u8> {
        while self.source.get(self.at) == Some(&b' ') {
            self.at += 1;
        }
        self.source.get(self.at).copied()
    }

    fn sum(&mut self) -> Result<i64, String> {
        let mut left = self.product()?;
        while let Some(operator @ (b'+' | b'-')) = self.peek() {
            self.at += 1;
            let right = self.product()?;
            left = match operator {
                b'+' => left.checked_add(right),
                _ => left.checked_sub(right),
            }
            .ok_or("overflow")?;
        }
        Ok(left)
    }

    fn product(&mut self) -> Result<i64, String> {
        let mut left = self.operand()?;
        while let Some(operator @ (b'*' | b'/' | b'%')) = self.peek() {
            self.at += 1;
            let right = self.operand()?;
            if operator != b'*' && right == 0 {
                return Err("division by zero".into());
            }
            left = match operator {
                b'*' => left.checked_mul(right),
                b'/' => left.checked_div(right),
                // The smallest value % -1 is 0, which checked_rem refuses.
                _ => Some(left.wrapping_rem(right)),
            }
            .ok_or("overflow")?;
        }
        Ok(left)
    }

    fn operand(&mut self) -> Result<i64, String> {
        match self.peek() {
            Some(b'-') => {
                self.at += 1;
                Ok(self.operand()?.checked_neg().ok_or("overflow")?)
            }
            Some(b'(') => {
                self.at += 1;
                let value = self.sum()?;
                if self.peek() != Some(b')') {
                    return Err(format!("expected ) at offset {}", self.at));
                }
                self.at += 1;
                Ok(value)
            }
            Some(b'0'..=b'9') => self.number(),
            _ => Err(format!("expected a number at offset {}", self.at)),
        }
    }

    fn number(&mut self) -> Result<i64, String> {
        let mut value: i64 = 0;
        while let Some(digit @ b'0'..=b'9') = self.source.get(self.at) {
            value = value
                .checked_mul(10)
                .and_then(|v| v.checked_add(i64::from(digit - b'0')))
                .ok_or("number too large")?;
            self.at += 1;
        }
        Ok(value)
    }
}

fn run() -> Result<i64, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [source] = args.as_slice() else {
        return Err("usage: app EXPRESSION".into());
    };
    let mut parser = Parser { source: source.as_bytes(), at: 0 };
    let value = parser.sum()?;
    match parser.peek() {
        None => Ok(value),
        Some(_) => Err(format!("unexpected character at offset {}", parser.at)),
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(value) => {
            println!("{value}");
            ExitCode::SUCCESS
        }
        Err(message) => {
            eprintln!("{message}");
            ExitCode::FAILURE
        }
    }
}
