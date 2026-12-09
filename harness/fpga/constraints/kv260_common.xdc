# ==============================================================================
# KV260 (xck26-sfvc784-2LV-c) 通用 FPGA 约束模板（与具体业务 RTL 解耦）
# ==============================================================================

# 启用 Bitstream 压缩，显著减小 .bit 体积并加快 PYNQ Overlay 动态加载速度
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]

# 若后续在顶层包装器中使用静态配置寄存器（通过 AXI-Lite 在启动前写入、计算期不变），
# 可在具体集成 XDC 中放开类似的 false_path（示例，按实际模块实例名替换）：
# set_false_path -from [get_cells -hier -filter {NAME =~ *u_cfg_regs/cfg_static*}]

# 异步复位同步器（若存在跨时钟域复位）建议在 RTL 内打 ASYNC_REG 属性，而非全局 false_path
