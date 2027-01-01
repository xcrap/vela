# UI elapsed times

Each number is the median in milliseconds per frame or operation from the named harness. A dash means the harness has no result for that row. The workloads and timing boundaries differ. No row qualifies for the strict CPU comparison. See the [method and differences](../../ui/README.md).

| Scenario | Vela | BloodUI | GPUI | Rune |
|---|---:|---:|---:|---:|
| `dashboard_table_3000_click` | 0.046875 | 3.695604 | — | — |
| `dashboard_table_3000_compile_frame` | 0.047125 | 0.003580 | — | — |
| `dashboard_table_3000_hover` | 0.266833 | 6.253052 | 47.783806 | — |
| `dashboard_table_3000_refresh` | 26.700458 | 4.280885 | 57.070540 | — |
| `dashboard_table_3000_scroll` | 0.096041 | 6.242959 | 43.856400 | — |
| `dashboard_table_300_hover` | 0.013583 | 0.358383 | 4.469285 | — |
| `dashboard_table_300_refresh` | 1.379709 | 0.383693 | 4.430982 | — |
| `dashboard_table_300_scroll` | 0.032375 | 0.551266 | 4.353405 | — |
| `dashboard_table_30_hover` | 0.009541 | 0.068728 | 0.600518 | — |
| `dashboard_table_30_refresh` | 0.178000 | 0.082239 | 0.574642 | — |
| `dashboard_table_30_scroll` | 0.009791 | 0.069978 | 0.437390 | — |
| `dynamic_list_churn_virt` | 0.009417 | 0.382855 | — | 0.485750 |
| `editor_typing` | 0.011209 | 0.422206 | — | 0.093479 |
| `grid_13k_eager` | 11.313292 | 4.818980 | — | 4.074166 |
| `grid_13k_virt` | 2.145166 | 0.957570 | — | 0.626167 |
| `interactive_rows_30` | 0.031000 | — | 0.076221 | — |
| `interactive_rows_300` | 0.300875 | — | 0.511021 | — |
| `interactive_rows_3000` | 5.056000 | — | 4.607642 | — |
| `micro_caret_move` | 0.000129 | — | — | 0.000021 |
| `micro_cold_wrap` | 0.099299 | 0.021508 | — | 0.013695 |
| `micro_point_hit` | 0.000035 | 0.000011 | — | 0.000064 |
| `micro_point_hit_all` | 0.000034 | 0.000036 | — | 0.000076 |
| `micro_rewrap` | 0.063874 | — | — | 0.004924 |
| `micro_warm_shape` | 0.000162 | 0.007293 | — | 0.000034 |
| `realistic_ui_agent_streaming` | 0.083334 | 0.151492 | 0.700192 | — |
| `realistic_ui_cursor_blink` | 0.085334 | 0.129478 | 1.257678 | — |
| `realistic_ui_editor_scroll` | 0.087292 | 0.216570 | 1.960189 | — |
| `realistic_ui_font_zoom` | 0.194125 | 0.226375 | 28.449340 | — |
| `realistic_ui_full_refresh` | 0.142958 | 0.299307 | 2.718213 | — |
| `realistic_ui_hover` | 0.089417 | 0.079719 | 0.703124 | — |
| `realistic_ui_project_panel_navigation` | 0.117375 | 0.076146 | 0.742158 | — |
| `realistic_ui_typing` | 0.144875 | 0.122631 | 1.665001 | — |
| `realistic_ui_window_resize` | 0.141750 | 0.227180 | 3.437634 | — |
| `rebuild_50k_eager` | 28.871959 | 214.646292 | — | 304.741041 |
| `rebuild_50k_virt` | 0.009791 | 0.106944 | — | 0.450209 |
| `resize_10k_eager` | 4.517042 | 10.689583 | — | 18.690959 |
| `resize_10k_virt` | 0.022416 | 0.062829 | — | 0.215792 |
| `side_spring_split` | 0.366417 | — | — | 1.407833 |
| `static_repaint` | 0.009542 | 0.114656 | — | 0.125500 |
| `uniform_list_1m_scroll` | 0.014625 | 0.031901 | — | — |
