# Hybrid Top-Level PDN for Hierarchical P_H=4 msa2_attention (ASAP7)
# Connects:
#   - Standard cells: M1/M2 followpins -> M5 (V) -> M6 (H)
#   - 4x hardened msa2_mac_lane macros (M5 power pins): M5 <-> M6
#   - 13x FakeRAM SRAM macros (M4 power pins): M4 <-> M5

set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}

####################################
# Standard cell grid
####################################
define_pdn_grid -name {top} -voltage_domains {CORE} -pins {M6}
add_pdn_stripe -grid {top} -layer {M1} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M2} -width {0.018} -pitch {0.54} -offset {0} -followpins
add_pdn_stripe -grid {top} -layer {M5} -width {0.12} -spacing {0.072} -pitch {5.4} -offset {0.300}
add_pdn_stripe -grid {top} -layer {M6} -width {0.288} -spacing {0.096} -pitch {5.4} -offset {0.513}

add_pdn_connect -grid {top} -layers {M1 M2}
add_pdn_connect -grid {top} -layers {M2 M5}
add_pdn_connect -grid {top} -layers {M5 M6}

####################################
# Hardened msa2_mac_lane macros (M5 pins from BLOCK_grid_strategy.tcl)
####################################
define_pdn_grid -name {LaneMacroGrid} -voltage_domains {CORE} -macro \
  -cells {msa2_mac_lane} -halo {1.9 1.9 1.9 1.9}
add_pdn_connect -grid {LaneMacroGrid} -layers {M5 M6}

####################################
# FakeRAM SRAM macros (M4 pins)
####################################
define_pdn_grid -name {SramMacroGrid} -voltage_domains {CORE} -macro \
  -cells {fakeram_512x128 fakeram7_64x256 fakeram_2048x128 fakeram7_128x64} \
  -halo {1.9 1.9 1.9 1.9}
add_pdn_connect -grid {SramMacroGrid} -layers {M4 M5}
