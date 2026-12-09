# Explicit 17-macro Pin-Inward placement on 760.05 x 710.10 um die (Core 25.0..735.0 x 25.1..685.0 um)
# 1) 4x KV_RAM (33.25 x 46.8, MY -> pins face RIGHT into 2x2 lane array)
place_macro -macro_name {gen_kv_bank\[0\].gen_kv_mac\[0\].u_kv.genblk1.gen_64x256.u_macro} -location {40.0 90.0}  -orientation MY
place_macro -macro_name {gen_kv_bank\[0\].gen_kv_mac\[1\].u_kv.genblk1.gen_64x256.u_macro} -location {40.0 210.0} -orientation MY
place_macro -macro_name {gen_kv_bank\[1\].gen_kv_mac\[0\].u_kv.genblk1.gen_64x256.u_macro} -location {40.0 330.0} -orientation MY
place_macro -macro_name {gen_kv_bank\[1\].gen_kv_mac\[1\].u_kv.genblk1.gen_64x256.u_macro} -location {40.0 450.0} -orientation MY

# 2) 4x hardened msa2_mac_lane macros (205.2 x 235.44, 2x2 grid in center with >=23um channels)
place_macro -macro_name {gen_lane\[0\].u_lane} -location {100.0 55.0}  -orientation R0
place_macro -macro_name {gen_lane\[1\].u_lane} -location {100.0 315.0} -orientation R0
place_macro -macro_name {gen_lane\[2\].u_lane} -location {328.0 55.0}  -orientation R0
place_macro -macro_name {gen_lane\[3\].u_lane} -location {328.0 315.0} -orientation R0

# 3) 4x Q_RAM (66.5 x 42.0, Top edge above 2x2 lanes, >=64um open channel!)
place_macro -macro_name {gen_qram\[0\].u_qram.gen_512x128.u_macro} -location {105.0 615.0} -orientation R0
place_macro -macro_name {gen_qram\[1\].u_qram.gen_512x128.u_macro} -location {210.0 615.0} -orientation R0
place_macro -macro_name {gen_qram\[2\].u_qram.gen_512x128.u_macro} -location {315.0 615.0} -orientation R0
place_macro -macro_name {gen_qram\[3\].u_qram.gen_512x128.u_macro} -location {420.0 615.0} -orientation R0

# 4) 4x O_ACC (66.5 x 166.6, 2x2 on Right, R0 -> pins face LEFT) + ML_RAM top-right
place_macro -macro_name {gen_oacc\[0\].u_oacc.genblk1.genblk1.genblk1.gen_2048x128.u_macro} -location {655.0 55.0}  -orientation R0
place_macro -macro_name {gen_oacc\[1\].u_oacc.genblk1.genblk1.genblk1.gen_2048x128.u_macro} -location {655.0 250.0} -orientation R0
place_macro -macro_name {gen_oacc\[2\].u_oacc.genblk1.genblk1.genblk1.gen_2048x128.u_macro} -location {565.0 55.0}  -orientation R0
place_macro -macro_name {gen_oacc\[3\].u_oacc.genblk1.genblk1.genblk1.gen_2048x128.u_macro} -location {565.0 250.0} -orientation R0

place_macro -macro_name {u_mlram.genblk1.genblk1.genblk1.genblk1.gen_128x64.u_macro} -location {530.0 625.0} -orientation R0
