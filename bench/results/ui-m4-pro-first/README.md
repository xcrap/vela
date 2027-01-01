# UI elapsed times

Each number is the median in milliseconds per frame or operation from the named harness. A dash means the harness has no result for that row. The workloads and timing boundaries differ. No row qualifies for the strict CPU comparison. See the [method and differences](../../ui/README.md).

| Scenario | Vela | BloodUI | GPUI | Rune |
|---|---:|---:|---:|---:|
| `dashboard_table_3000_click` | 38.044958 | 4.049500 | — | — |
| `dashboard_table_3000_compile_frame` | 0.047416 | 0.008086 | — | — |
| `dashboard_table_3000_hover` | 20.318667 | 20.732000 | 35.784239 | — |
| `dashboard_table_3000_refresh` | 29.099334 | 3.692000 | 53.078557 | — |
| `dashboard_table_3000_scroll` | 28.664375 | 15.705542 | 32.543647 | — |
| `dashboard_table_300_hover` | 1.823875 | 0.558818 | 3.255685 | — |
| `dashboard_table_300_refresh` | 1.773458 | 0.358591 | 4.673886 | — |
| `dashboard_table_300_scroll` | 2.556792 | 0.389219 | 3.314269 | — |
| `dashboard_table_30_hover` | 0.183417 | 0.200629 | 0.530530 | — |
| `dashboard_table_30_refresh` | 0.177792 | 0.065729 | 0.489942 | — |
| `dashboard_table_30_scroll` | 0.268833 | 0.065319 | 0.545236 | — |
| `dynamic_list_churn_virt` | 0.012583 | 0.300298 | — | 0.361708 |
| `editor_typing` | 0.010000 | 0.410275 | — | 0.078771 |
| `grid_13k_eager` | 10.199833 | 3.764959 | — | 3.610458 |
| `grid_13k_virt` | 0.761292 | 0.606294 | — | 0.620709 |
| `interactive_rows_30` | 0.044709 | — | 0.070134 | — |
| `interactive_rows_300` | 0.546500 | — | 0.327581 | — |
| `interactive_rows_3000` | 6.562833 | — | 3.282870 | — |
| `micro_caret_move` | 0.000245 | — | — | 0.000019 |
| `micro_cold_wrap` | 0.945398 | 0.023943 | — | 0.013138 |
| `micro_point_hit` | 0.000123 | 0.000012 | — | 0.000061 |
| `micro_point_hit_all` | 0.000164 | 0.000037 | — | 0.000073 |
| `micro_rewrap` | 0.977889 | — | — | 0.004568 |
| `micro_warm_shape` | 0.000338 | 0.006994 | — | 0.000032 |
| `realistic_ui_agent_streaming` | 0.198000 | 0.170277 | 0.726007 | — |
| `realistic_ui_cursor_blink` | 0.172708 | 0.138711 | 0.894763 | — |
| `realistic_ui_editor_scroll` | 0.175209 | 0.192448 | 1.560463 | — |
| `realistic_ui_font_zoom` | 0.175250 | 0.226584 | 20.272842 | — |
| `realistic_ui_full_refresh` | 0.112958 | 0.244272 | 1.862625 | — |
| `realistic_ui_hover` | 0.113583 | 0.065267 | 0.630127 | — |
| `realistic_ui_project_panel_navigation` | 0.113083 | 0.087354 | 0.577633 | — |
| `realistic_ui_typing` | 0.135208 | 0.176311 | 1.343697 | — |
| `realistic_ui_window_resize` | 0.113208 | 0.228984 | 2.333997 | — |
| `rebuild_50k_eager` | 41.373541 | 176.649146 | — | 268.797375 |
| `rebuild_50k_virt` | 0.012666 | 0.070938 | — | 0.433667 |
| `resize_10k_eager` | 5.752667 | 11.343333 | — | 13.259875 |
| `resize_10k_virt` | 0.012167 | 0.072267 | — | 0.387167 |
| `side_spring_split` | 0.402625 | — | — | 0.941625 |
| `static_repaint` | 0.010834 | 0.101587 | — | 0.125542 |
| `uniform_list_1m_scroll` | 0.017375 | 0.031019 | — | — |
