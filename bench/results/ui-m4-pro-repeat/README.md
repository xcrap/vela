# UI elapsed times

Each number is the median in milliseconds per frame or operation from the named harness. A dash means the harness has no result for that row. The workloads and timing boundaries differ. No row qualifies for the strict CPU comparison. See the [method and differences](../../ui/README.md).

| Scenario | Vela | BloodUI | GPUI | Rune |
|---|---:|---:|---:|---:|
| `dashboard_table_3000_click` | 25.223042 | 5.081125 | — | — |
| `dashboard_table_3000_compile_frame` | 0.047791 | 0.003420 | — | — |
| `dashboard_table_3000_hover` | 24.129667 | 4.582323 | 45.798983 | — |
| `dashboard_table_3000_refresh` | 23.872666 | 3.589125 | 34.949339 | — |
| `dashboard_table_3000_scroll` | 25.276875 | 4.877125 | 45.091825 | — |
| `dashboard_table_300_hover` | 1.588458 | 0.595788 | 3.542701 | — |
| `dashboard_table_300_refresh` | 1.717292 | 0.360232 | 3.742117 | — |
| `dashboard_table_300_scroll` | 2.023250 | 0.404195 | 3.271529 | — |
| `dashboard_table_30_hover` | 0.172917 | 0.077278 | 0.438796 | — |
| `dashboard_table_30_refresh` | 0.181375 | 0.058148 | 0.421853 | — |
| `dashboard_table_30_scroll` | 0.179042 | 0.061291 | 0.417878 | — |
| `dynamic_list_churn_virt` | 0.012458 | 0.455639 | — | 0.366708 |
| `editor_typing` | 0.019750 | 0.375121 | — | 0.096771 |
| `grid_13k_eager` | 6.565209 | 3.564437 | — | 5.535167 |
| `grid_13k_virt` | 0.755667 | 0.624357 | — | 0.742125 |
| `interactive_rows_30` | 0.039708 | — | 0.475856 | — |
| `interactive_rows_300` | 0.520750 | — | 0.576819 | — |
| `interactive_rows_3000` | 4.849000 | — | 4.940026 | — |
| `micro_caret_move` | 0.000130 | — | — | 0.000019 |
| `micro_cold_wrap` | 1.072961 | 0.030756 | — | 0.013904 |
| `micro_point_hit` | 0.000124 | 0.000011 | — | 0.000063 |
| `micro_point_hit_all` | 0.000190 | 0.000038 | — | 0.000078 |
| `micro_rewrap` | 1.088970 | — | — | 0.004841 |
| `micro_warm_shape` | 0.000163 | 0.006591 | — | 0.000034 |
| `realistic_ui_agent_streaming` | 0.112000 | 0.179301 | 0.797019 | — |
| `realistic_ui_cursor_blink` | 0.125666 | 0.116857 | 0.929756 | — |
| `realistic_ui_editor_scroll` | 0.114791 | 0.189542 | 1.947473 | — |
| `realistic_ui_font_zoom` | 0.171708 | 0.340729 | 24.948624 | — |
| `realistic_ui_full_refresh` | 0.106417 | 0.215814 | 2.093253 | — |
| `realistic_ui_hover` | 0.182834 | 0.061826 | 0.661658 | — |
| `realistic_ui_project_panel_navigation` | 0.107166 | 0.078137 | 0.621322 | — |
| `realistic_ui_typing` | 0.114833 | 0.128085 | 1.912148 | — |
| `realistic_ui_window_resize` | 0.107083 | 0.227334 | 2.303934 | — |
| `rebuild_50k_eager` | 30.895750 | 191.650147 | — | 279.003459 |
| `rebuild_50k_virt` | 0.021417 | 0.079394 | — | 0.697458 |
| `resize_10k_eager` | 4.185042 | 10.477479 | — | 14.190416 |
| `resize_10k_virt` | 0.012667 | 0.044898 | — | 0.171959 |
| `side_spring_split` | 0.396416 | — | — | 1.053792 |
| `static_repaint` | 0.010417 | 0.095959 | — | 0.127042 |
| `uniform_list_1m_scroll` | 0.017000 | 0.029605 | — | — |
