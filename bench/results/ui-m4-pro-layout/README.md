# Vela frame and text measurements

Median wall-clock milliseconds per operation on a busy Apple M4 Pro running macOS 27.2.1. Each column includes all 40 workloads with 3 warm-ups and 11 measured samples. The [four-engine CPU verdicts](../../ui/README.md) use a different harness. Host mounting and presentation are excluded.

The [previous repeat](../ui-m4-pro-repeat/vela.json) rebuilt the dashboard on each interaction. The [retained run](../ui-m4-pro-retained/vela.json) reuses the scene on hover, click and scroll, and checks its output against a fresh build. Full refresh still builds a tree. The [layout run](vela.json) initializes contiguous frame records and avoids reading unused constraints. The [batch run](vela-batch.json) adds single-pass sizing for equal cells. Each file contains individual frame stages or microbenchmark checksums. The latest sources are in [Vela UI](https://github.com/xcrap/vela-ui/tree/7ac57f79cc14c58d904fd403636726ec75a6a019).

| Scenario | Previous repeat | Retained | Layout | Batch |
|---|---:|---:|---:|---:|
| `dashboard_table_3000_click` | 25.223042 | 0.046875 | 0.049333 | 0.047875 |
| `dashboard_table_3000_compile_frame` | 0.047791 | 0.047125 | 0.047041 | 0.130417 |
| `dashboard_table_3000_hover` | 24.129667 | 0.266833 | 0.047833 | 0.047292 |
| `dashboard_table_3000_refresh` | 23.872666 | 26.700458 | 20.385417 | 17.799375 |
| `dashboard_table_3000_scroll` | 25.276875 | 0.096041 | 0.055208 | 0.048208 |
| `dashboard_table_300_hover` | 1.588458 | 0.013583 | 0.015166 | 0.013500 |
| `dashboard_table_300_refresh` | 1.717292 | 1.379709 | 1.425834 | 1.441542 |
| `dashboard_table_300_scroll` | 2.023250 | 0.032375 | 0.031417 | 0.013791 |
| `dashboard_table_30_hover` | 0.172917 | 0.009541 | 0.010083 | 0.021417 |
| `dashboard_table_30_refresh` | 0.181375 | 0.178000 | 0.130667 | 0.252791 |
| `dashboard_table_30_scroll` | 0.179042 | 0.009791 | 0.021875 | 0.010000 |
| `dynamic_list_churn_virt` | 0.012458 | 0.009417 | 0.009041 | 0.009042 |
| `editor_typing` | 0.019750 | 0.011209 | 0.010083 | 0.010583 |
| `grid_13k_eager` | 6.565209 | 11.313292 | 7.070292 | 6.227875 |
| `grid_13k_virt` | 0.755667 | 2.145166 | 1.158833 | 0.691375 |
| `interactive_rows_30` | 0.039708 | 0.031000 | 0.051292 | 0.028542 |
| `interactive_rows_300` | 0.520750 | 0.300875 | 0.506375 | 0.540125 |
| `interactive_rows_3000` | 4.849000 | 5.056000 | 4.966459 | 4.436917 |
| `micro_caret_move` | 0.000130 | 0.000129 | 0.000308 | 0.000128 |
| `micro_cold_wrap` | 1.072961 | 0.099299 | 0.097078 | 0.152609 |
| `micro_point_hit` | 0.000124 | 0.000035 | 0.000036 | 0.000037 |
| `micro_point_hit_all` | 0.000190 | 0.000034 | 0.000035 | 0.000057 |
| `micro_rewrap` | 1.088970 | 0.063874 | 0.054598 | 0.033590 |
| `micro_warm_shape` | 0.000163 | 0.000162 | 0.000322 | 0.000359 |
| `realistic_ui_agent_streaming` | 0.112000 | 0.083334 | 0.135083 | 0.132833 |
| `realistic_ui_cursor_blink` | 0.125666 | 0.085334 | 0.131625 | 0.106416 |
| `realistic_ui_editor_scroll` | 0.114791 | 0.087292 | 0.082458 | 0.086833 |
| `realistic_ui_font_zoom` | 0.171708 | 0.194125 | 0.129208 | 0.186666 |
| `realistic_ui_full_refresh` | 0.106417 | 0.142958 | 0.082750 | 0.130708 |
| `realistic_ui_hover` | 0.182834 | 0.089417 | 0.088500 | 0.083250 |
| `realistic_ui_project_panel_navigation` | 0.107166 | 0.117375 | 0.132667 | 0.084875 |
| `realistic_ui_typing` | 0.114833 | 0.144875 | 0.082625 | 0.083750 |
| `realistic_ui_window_resize` | 0.107083 | 0.141750 | 0.083083 | 0.081833 |
| `rebuild_50k_eager` | 30.895750 | 28.871959 | 21.314667 | 19.490542 |
| `rebuild_50k_virt` | 0.021417 | 0.009791 | 0.009500 | 0.020125 |
| `resize_10k_eager` | 4.185042 | 4.517042 | 2.866125 | 4.103417 |
| `resize_10k_virt` | 0.012667 | 0.022416 | 0.009209 | 0.009417 |
| `side_spring_split` | 0.396416 | 0.366417 | 0.493500 | 0.482250 |
| `static_repaint` | 0.010417 | 0.009542 | 0.010334 | 0.009917 |
| `uniform_list_1m_scroll` | 0.017000 | 0.014625 | 0.012167 | 0.013166 |

## Paired investigation of the full refresh

The two intermediate builds used the same compiler, native host and dashboard. Run order reversed for the second pair. Each file contains 25 measured 3,000-row refreshes after three warm-ups. Columns are build time, layout time and display-list time in nanoseconds, command count and content height. The median total uses each sample's sum. The two builds were temporary local builds made between the retained and batch runs.

| Run | Frame median (ms) | Layout median (ms) |
|---|---:|---:|
| [Retained · 1](paired-after2-0) | 21.084 | 14.465 |
| [Layout · 2](paired-after3-1) | 19.538 | 12.995 |
| [Layout · 3](paired-after3-2) | 20.174 | 15.190 |
| [Retained · 4](paired-after2-3) | 23.622 | 15.520 |
