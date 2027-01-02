# First candidate

See the [protocol and raw samples](README.md) for units, trial counts and verdict rules.

## Every pass checked

| File | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| gsoc-2018.json | ms | 5.5597 / 5.6324 | 5.5148 / 5.6561 | 7.5101 / 7.7687 | 6.6154 / 7.4125 | noise | win | win |
| canada.json | ms | 2.6818 / 2.7366 | 2.7161 / 2.9406 | 7.4580 / 7.7657 | 4.3174 / 4.2996 | noise | win | win |
| citm_catalog.json | ms | 1.0521 / 1.0433 | 1.2194 / 1.3165 | 2.3261 / 2.4351 | 1.5481 / 1.6216 | win | win | win |
| small-empty.json | ns | 34.4 / 36.0 | 18.9 / 18.6 | 9.8 / 9.7 | 33.4 / 26.8 | loss | loss | noise |
| small-decimal.json | ns | 44.0 / 44.4 | 34.2 / 35.7 | 31.4 / 29.0 | 55.5 / 46.9 | loss | loss | noise |
| small-exponent.json | ns | 53.9 / 53.7 | 46.0 / 41.6 | 40.0 / 40.0 | 48.6 / 50.3 | noise | loss | noise |
| small-point.json | ns | 83.1 / 81.6 | 79.6 / 83.2 | 93.6 / 95.2 | 99.1 / 95.6 | noise | noise | noise |
| small-eight.json | ns | 172.1 / 176.0 | 176.5 / 151.8 | 199.2 / 181.5 | 210.3 / 219.7 | noise | noise | noise |
| small-message.json | ns | 203.4 / 198.5 | 298.8 / 315.8 | 620.0 / 621.8 | 315.2 / 378.1 | noise | win | win |
| small-order.json | ns | 663.7 / 698.4 | 944.9 / 969.7 | 1897.2 / 2117.6 | 1191.9 / 1345.9 | win | win | win |
| small-800.json | ns | 2090.8 / 2016.7 | 1694.7 / 1781.1 | 2443.6 / 2529.9 | 1791.4 / 1929.3 | noise | noise | noise |
| small-3200.json | ns | 7531.2 / 8045.2 | 6469.1 / 7259.1 | 9175.1 / 9940.7 | 7027.4 / 7021.5 | noise | noise | noise |

## Structure and rounding

| File | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| citm_catalog.json | ms | 1.2427 / 1.2904 | 1.5783 / 1.5099 | 2.9121 / 2.7738 | 2.0095 / 1.9543 | noise | win | win |
| compact.json | ms | 0.6713 / 0.9109 | 0.9687 / 1.3806 | 1.6152 / 2.1749 | 1.7696 / 2.0996 | win | win | win |
| sides.json | ms | 0.1343 / 0.1003 | 0.4196 / 0.2908 | 0.6406 / 0.4962 | 0.7282 / 0.5941 | win | win | win |
| ties.json | ms | 0.1232 / 0.1160 | 0.4569 / 0.3634 | 0.6346 / 0.5364 | 0.8751 / 0.7271 | win | win | win |

## Public driver

| File | Unit | Vela | Blood | Rust | simdjson | vs Blood | vs Rust | vs simdjson |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| gsoc-2018.json | ms | 5.3686 / 5.5466 | 6.1903 / 5.8966 | 7.9275 / 7.6174 | 7.0011 / 7.3135 | noise | win | win |
| canada.json | ms | 3.3984 / 2.6563 | 3.1586 / 2.7694 | 8.4056 / 7.9639 | 4.6113 / 4.3157 | noise | win | win |
| citm_catalog.json | ms | 1.0364 / 0.9629 | 1.4543 / 1.3074 | 2.8583 / 2.5385 | 1.9413 / 1.5740 | win | win | win |
