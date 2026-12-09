# source_map

Every mark and the source cell it carries. Machine-readable
facts (anchor resolution, values, outliers) are in
`source_map.json`; re-read any anchor with
`python3 scripts/sciplot.py read '<anchor>'`.

| chart | element | x | series | drawn | source cell / reason |
|---|---|---|---|---|---|
| diagram | dg-node-n1 | n1 | — | yes | T:note.txt#p1 |
| diagram | dg-node-n2 | n2 | — | yes | T:note.txt#p1 |
| diagram | dg-node-n3 | n3 | — | yes | T:note.txt#p1 |
| diagram | dg-edge-0 | n1->n2 | — | yes | T:note.txt#p1 |
| diagram | dg-edge-1 | n2->n3 | — | yes | T:note.txt#p1 |
