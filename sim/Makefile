# cocotb tests for udp_extract
#   make                                  run all tests (Icarus)
#   make WAVES=1                          also dump a waveform
#   make COCOTB_TEST_FILTER=t1_hello_fpga run one test

SIM ?= icarus
TOPLEVEL_LANG = verilog

VERILOG_SOURCES = $(PWD)/../rtl/udp_extract.v
COCOTB_TOPLEVEL = udp_extract
COCOTB_TEST_MODULES = test_udp_payload_extract

include $(shell cocotb-config --makefiles)/Makefile.sim
