# B4-R01 固定 main 与候选 legacy 路径对照

- 用例数：17
- 候选失败数：0
- 新增失败：0
- 非预期几何差异：0

| 用例 | 分类 | main | 候选 | 候选验证 | 非目标保护 | 身份 |
|---|---|---|---|---|---|---|
| center_distance_circles | preserved_exact | True | True | True | True | True |
| center_distance_ellipse | preserved_exact | True | True | True | True | True |
| center_distance_exact_line | candidate_repairs_legacy_failure | False | True | True | True | True |
| center_distance_fixed_reference | preserved_exact | True | True | True | True | True |
| concentric_circles | preserved_exact | True | True | True | True | True |
| equal_radius_arcs | preserved_exact | True | True | True | True | True |
| equal_radius_circles | preserved_exact | True | True | True | True | True |
| equal_size_exact_line_shape | candidate_repairs_legacy_failure | False | True | True | True | True |
| equal_size_rectangles | preserved_exact | True | True | True | True | True |
| equal_size_rectangles_reordered | preserved_exact | True | True | True | True | True |
| equal_size_then_center_distance | preserved_exact | True | True | True | True | True |
| exact_arc_center_distance | candidate_repairs_legacy_failure | False | True | True | True | True |
| mixed_units_center_distance | preserved_exact | True | True | True | True | True |
| parallel_exact_line | preserved_exact | True | True | True | True | True |
| parallel_lines | preserved_exact | True | True | True | True | True |
| parallel_polyline | preserved_exact | True | True | True | True | True |
| perpendicular_lines | preserved_exact | True | True | True | True | True |
