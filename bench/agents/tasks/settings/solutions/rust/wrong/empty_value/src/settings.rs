//! Reads settings of the form `key = value`, grouped in sections.

/// A setting with its full name.
pub struct Setting {
    name: String,
    value: String,
}

/// Removes the spaces and tabs at both ends.
fn trim(value: &str) -> &str {
    value.trim_matches([' ', '\t'])
}

/// The full name of a key, such as `server.port`.
fn qualify(section: &str, key: &str) -> String {
    if section.is_empty() {
        key.to_string()
    } else {
        format!("{section}.{key}")
    }
}

/// Returns every setting in the order of the file.
pub fn parse(data: &str) -> Result<Vec<Setting>, String> {
    let mut settings = Vec::new();
    let mut section = "";
    for (i, line) in data.split('\n').enumerate() {
        let number = i + 1;
        let line = trim(line);
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        if line.starts_with('[') {
            if !line.ends_with(']') {
                return Err(format!("line {number}: missing ]"));
            }
            section = trim(&line[1..line.len() - 1]);
        } else {
            let parts: Vec<&str> = line.splitn(2, '=').collect();
            if parts.len() < 2 {
                return Err(format!("line {number}: missing ="));
            }
            let key = trim(parts[0]);
            if key.is_empty() {
                return Err(format!("line {number}: empty key"));
            }
            settings.push(Setting {
                name: qualify(section, key),
                value: trim(parts[1]).to_string(),
            });
        }
    }
    Ok(settings)
}

/// Finds the value of a setting by its full name. The last one applies.
pub fn lookup<'a>(settings: &'a [Setting], name: &str) -> Result<&'a str, String> {
    let mut found = "";
    for setting in settings {
        if setting.name == name {
            found = &setting.value;
        }
    }
    if found.is_empty() {
        return Err(format!("key is not set: {name}"));
    }
    Ok(found)
}
