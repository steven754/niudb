//! Validate a complete CSV before sending any data to the database driver.
use serde_json::{json, Value};
use std::collections::HashSet;
pub fn parse(raw: &str) -> Result<Value, &'static str> {
    let mut reader = csv::Reader::from_reader(raw.as_bytes());
    let headers = reader.headers().map_err(|_| "无法解析表头")?.clone();
    let mut unique = HashSet::new();
    if headers.is_empty()
        || headers.len() > 128
        || !headers.iter().all(|x| {
            !x.is_empty()
                && x.len() <= 63
                && !x.starts_with('$')
                && x.chars().all(|c| c == '_' || c.is_alphanumeric())
                && unique.insert(x.to_lowercase())
        })
    {
        return Err("需要 1–128 个互不重复的列名，只能包含字母、数字、汉字与下划线");
    }
    let mut rows = Vec::new();
    for r in reader.records() {
        if rows.len() >= 10000 {
            return Err("单次最多导入 10000 行");
        }
        let r = r.map_err(|_| "CSV 列数不一致或编码错误")?;
        rows.push(r.iter().map(str::to_owned).collect::<Vec<_>>());
    }
    if rows.is_empty() {
        return Err("CSV 中没有数据行");
    }
    Ok(json!({"columns":headers.iter().collect::<Vec<_>>(),"rows":rows}))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn fields() {
        let v = parse("姓名,info\n用户,\"1,2\"").unwrap();
        assert_eq!(v["rows"][0][1], "1,2");
    }
    #[test]
    fn invalid() {
        for raw in ["", "a,a\n1,2", "a,b\n1", "a\n", "$foo\nx", "a;\nx"] {
            assert!(parse(raw).is_err())
        }
    }
}
