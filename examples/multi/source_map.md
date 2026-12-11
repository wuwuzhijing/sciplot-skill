# source_map

Every mark and the source cell it carries. Machine-readable
facts (anchor resolution, values, outliers) are in
`source_map.json`; re-read any anchor with
`python3 scripts/sciplot.py read '<anchor>'`.

- table `expression`: /10/cvz/guochuang/code/1bd90d8a/submission_v180_candidate/examples/multi/input/expression.csv (3 columns, 18 rows)

| chart | element | x | series | drawn | source cell / reason |
|---|---|---|---|---|---|
| a | a-box-0 | ctrl | GeneA | yes | D:expression#r1 |
| a | a-box-1 | ctrl | GeneB | yes | D:expression#r7 |
| a | a-box-2 | ctrl | GeneC | yes | D:expression#r13 |
| a | a-box-3 | trt | GeneA | yes | D:expression#r4 |
| a | a-box-4 | trt | GeneB | yes | D:expression#r10 |
| a | a-box-5 | trt | GeneC | yes | D:expression#r16 |
| b | b-bar-0 | ctrl | GeneA | yes | D:expression#r1 |
| b | b-bar-1 | ctrl | GeneB | yes | D:expression#r7 |
| b | b-bar-2 | ctrl | GeneC | yes | D:expression#r13 |
| b | b-bar-3 | trt | GeneA | yes | D:expression#r4 |
| b | b-bar-4 | trt | GeneB | yes | D:expression#r10 |
| b | b-bar-5 | trt | GeneC | yes | D:expression#r16 |
