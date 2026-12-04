// =======================================================================================
// This Sail RISC-V architecture model, comprising all files and
// directories except where otherwise noted is subject the BSD
// two-clause license in the LICENSE file.
//
// SPDX-License-Identifier: BSD-2-Clause
// =======================================================================================

// Callbacks for state-changing events

/// Called upon successful instruction fetch with the opcode.
/// If there is a fetch error then this is not called (but trap_callback() will be).
val fetch_callback = pure {cpp: "fetch_callback"} : forall 'n, 'n in {16, 32}. (bits('n)) -> unit
function fetch_callback(_) = ()

// The data effects carry the validity tag of the access beside its value, which
// is what makes the commit trace capability-widened rather than an integer
// trace with capability instructions in it (M0.12): a store of a capability and
// a store of the same 64 bits as data differ in the tag plane and nowhere else
// (R-15-007r, core/mem_metadata.sail).
val mem_write_callback = pure {cpp: "mem_write_callback"} : forall 'n, 0 < 'n <= max_mem_access . (/* access type */ string, /* addr */ physaddrbits, /* width */ int('n), /* value */ bits(8 * 'n), /* tag */ bool) -> unit
function mem_write_callback(_) = ()

val mem_read_callback = pure {cpp: "mem_read_callback"} : forall 'n, 0 < 'n <= max_mem_access . (/* access type */ string, /* addr */ physaddrbits, /* width */ int('n), /* value */ bits(8 * 'n), /* tag */ bool) -> unit
function mem_read_callback(_) = ()

val mem_write_u64_callback = pure {cpp: "mem_write_u64_callback"} : (/* access type */ string, /* addr */ physaddrbits, /* width */ mem_access_width, /* value */ bits(64), /* tag */ bool) -> unit
function mem_write_u64_callback(_) = ()

val mem_read_u64_callback = pure {cpp: "mem_read_u64_callback"} : (/* access type */ string, /* addr */ physaddrbits, /* width */ mem_access_width, /* value */ bits(64), /* tag */ bool) -> unit
function mem_read_u64_callback(_) = ()

// S6: a trusted observer sees conditioned root output, including internal draws.
// This never prints secret bytes and its fallback changes no architectural state.
val entropy_draw_callback = pure {cpp: "entropy_draw_callback"} : (bool, bits(64)) -> unit
function entropy_draw_callback(_) = ()

// Trusted development capture admits capacity before the root samples. Ordinary
// execution has no controller; its fallback changes no state or draw value.
val entropy_draw_begin_callback = pure {cpp: "entropy_draw_begin_callback"} : unit -> unit
function entropy_draw_begin_callback(_) = ()

// Ordinary development replay supplies its own entropy, never an archived draw.
// This identity fallback leaves every uninstrumented architectural result intact.
val entropy_draw_value_callback = pure {cpp: "entropy_draw_value_callback"} : bits(64) -> bits(64)
function entropy_draw_value_callback(value) = value

val mem_exception_callback = pure {cpp: "mem_exception_callback"} : (/* addr */ physaddrbits, /* exception code */ exc_code) -> unit
function mem_exception_callback(_) = ()

/// Called at the end of every step when PC is advanced to the next
/// instruction. This includes taken branches. It is not called when
/// the hart is waiting in WFI/WRS. The parameter is the new PC.
val pc_write_callback = pure {cpp: "pc_write_callback"} : (/* new_pc */ xlenbits) -> unit
function pc_write_callback(_) = ()

// A register write reports the whole capability: the register's 64 data bits,
// which are its integer reading, and the validity tag outside them, which is
// the only part of a capability a register's integer reading cannot show
// (R-15-007i, core/reg_type.sail). An integer write reports a cleared tag, and
// that is a fact about the write rather than a placeholder.
val xreg_full_write_callback = pure {cpp: "xreg_full_write_callback"} : (string, regidx, xlenbits, /* tag */ bool) -> unit
function xreg_full_write_callback(_) = ()

// The four capability registers that are not in the merged file
// (core/cap_regs.sail). They are written by exactly two mechanisms, a trap and
// `cspecialrw`, and neither is visible in the register-file trace above.
val scr_full_write_callback = pure {cpp: "scr_full_write_callback"} : (string, /* scr */ bits(5), xlenbits, /* tag */ bool) -> unit
function scr_full_write_callback(_) = ()

val csr_full_write_callback = pure {cpp: "csr_full_write_callback"} : (string, csreg, xlenbits) -> unit
function csr_full_write_callback(_) = ()

val csr_full_read_callback = pure {cpp: "csr_full_read_callback"} : (string, csreg, xlenbits) -> unit
function csr_full_read_callback(_) = ()

/// Called when control flow is redirected from just executing the next instruction.
/// This includes:
///
///  * Unconditional jumps (jal, jalr)
///  * Traps
///  * Returning from trap handlers (mret, sret)
///  * Conditional branches that are taken (even if the target is the same instruction that
///    would have been executed if they were not taken).
///
/// The parameter is the new PC. pc_write_callback() will also be called after
/// this with the same parameter.
val redirect_callback = pure {cpp: "redirect_callback"} : (/* new_pc */ xlenbits) -> unit
function redirect_callback(_) = ()

/// Called on interrupts and exceptions. The exc_code does not include the 'interrupt' bit which is
/// in a separate bool.
val trap_callback = pure {cpp: "trap_callback"} : (/* is_interrupt */ bool, /* interrupt/exception cause */ exc_code) -> unit
function trap_callback(_) = ()

/// Called on xrets (mret <=> true, sret <=> false).
val xret_callback = pure {cpp: "xret_callback"} : (/* is_mret */ bool) -> unit
function xret_callback(_) = ()

// Overloads for easier use of callbacks
function csr_name_write_callback(name : string, value : xlenbits) -> unit = {
  let csr = csr_name_map(name);
  csr_full_write_callback(name, csr, value);
}
function csr_id_write_callback(csr : csreg, value : xlenbits) -> unit = {
  let name = csr_name_map(csr);
  csr_full_write_callback(name, csr, value);
}
function csr_name_read_callback(name : string, value : xlenbits) -> unit = {
  let csr = csr_name_map(name);
  csr_full_read_callback(name, csr, value);
}
function csr_id_read_callback(csr : csreg, value : xlenbits) -> unit = {
  let name = csr_name_map(csr);
  csr_full_read_callback(name, csr, value);
}

overload csr_write_callback = {csr_name_write_callback, csr_id_write_callback, csr_full_write_callback}
overload csr_read_callback = {csr_name_read_callback, csr_id_read_callback, csr_full_read_callback}

// A 64-bit CSR is one register at XLEN=64: the high-half companion
// (`mstatush` and its kind) is an RV32 construct and goes with the RV32
// configuration itself, so there is no second callback to make.
function long_csr_write_callback(name : string, value : bits(64)) -> unit =
  csr_write_callback(name, value)
