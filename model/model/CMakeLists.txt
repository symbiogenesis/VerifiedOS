set(SAIL_MODULES "--all-modules" CACHE STRING "List of modules to compile into the model (defaults to all)")

# Common Sail flags for all commands.
set(sail_flags
    # Don't allow implicit var declaration (like Python). This is
    # deprecated because it is error-prone.
    --strict-var
    # bits('n) is only well-formed if 'n >= 0.
    --strict-bitvector
    # 2 ^ 'n is only well-formed if 'n >= 0.
    --strict-exponentials
    # Minimum required Sail compiler version.
    --require-version ${SAIL_REQUIRED_VER}
)

# Mirroring Sail's PRINT_EFFECTS flag
option(PRINT_EFFECTS "Pass PRINT_EFFECTS to Sail (used in the Rocq backend)" OFF)
if(PRINT_EFFECTS)
    list(APPEND sail_flags -D PRINT_EFFECTS)
endif()

# The common flags with the memo every Sail command uses but the SMT
# property test, which passes the flags alone and a memo of its own.
set(sail_common
    ${sail_flags}
    # Put Sail smt cache in /build directory since by default Sail will
    # place it in its working directory which is ${CMAKE_CURRENT_SOURCE_DIR}.
    --memo-z3-path "${CMAKE_CURRENT_BINARY_DIR}/sail_smt_cache"
)

set(project_file "riscv.sail_project")

# Reconfigure if the project file changes.
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${project_file})

# Get a semicolon-separated list of source files. This is not strictly correct
# because it will fail if a file contains a semicolon, but hopefully that's
# quite unlikely.
execute_process(
    WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
    COMMAND
        ${SAIL_BIN}
        ${project_file}
        --require-version ${SAIL_REQUIRED_VER}
        --all-modules
        --list-files-separated ";"
    OUTPUT_VARIABLE sail_srcs
    OUTPUT_STRIP_TRAILING_WHITESPACE
    COMMAND_ERROR_IS_FATAL ANY
)

############# C++ #############

# Generate C++ code from Sail model
set(c_model_no_ext "${CMAKE_BINARY_DIR}/sail_riscv_model")
set(c_model "${c_model_no_ext}.cpp")
set(c_model_header "${c_model_no_ext}.h")
# JSON schema for configuration file.
set(schema_file "${CMAKE_BINARY_DIR}/sail_riscv_config_schema.json")

if (COVERAGE)
    set(branch_info_file "${c_model_no_ext}.branch_info")
    set(coverage_args "--c-coverage" ${branch_info_file})
    set(coverage_cache_flag "--branch-info" ${branch_info_file})
else()
    set(branch_info_file)
    set(coverage_args)
    set(coverage_cache_flag)
endif()

sail_generated_command(
    STAMP "${CMAKE_CURRENT_BINARY_DIR}/cpp.stamp"
    DEPENDS ${sail_srcs} ${project_file} "${CMAKE_CURRENT_SOURCE_DIR}/run_sail_cached.py"
    OUTPUTS ${c_model} ${c_model_header} ${branch_info_file} ${schema_file}
    COMMENT "Building C++ code from Sail model"
    WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
    COMMAND
        ${Python3_EXECUTABLE}
        "${CMAKE_CURRENT_SOURCE_DIR}/run_sail_cached.py"
        --sail ${SAIL_BIN}
        --work-dir "${CMAKE_CURRENT_SOURCE_DIR}"
        --project-file "${CMAKE_CURRENT_SOURCE_DIR}/${project_file}"
        --loader-identity "${VOS_SAIL_LOADER_IDENTITY}"
        --out-prefix "${c_model_no_ext}"
        --schema "${schema_file}"
        ${coverage_cache_flag}
        --
        ${sail_common}
        # Output file (without extension).
        -o ${c_model_no_ext}
        # Generate a file containing information about all possible branches.
        # See https://github.com/rems-project/sail/blob/sail2/sailcov/README.md
        ${coverage_args}
        # Generate schema for configuration.
        --output-schema ${schema_file}

        # Optimisations.
        -O --Oconstant-fold
        # Cache Z3 results in z3_problems file to speed up incremental compilation.
        --memo-z3
        # Output C++ code.
        --cpp
        # In future we may have other models in other namespaces if we
        # do proper SoC modelling, e.g. plic, imsic, debug_module, etc.
        --cpp-namespace hart
        # Make the output Model class derive from a PlatformInterface class
        # Its public members become protected in Model.
        --cpp-derive-from "protected PlatformInterface"
        # Don't generate a main() function.
        --c-no-main
        # Extra #include's.
        --c-header-include riscv_platform_if.h
        --c-include riscv_softfloat.h
        # Don't dead-code eliminate these functions.
        --c-preserve init_model
        --c-preserve init_boot_requirements
        --c-preserve try_step
        --c-preserve tick_clock
        # The RoT watchdog's external slow-clock transition (sys/rot.sail,
        # R-15-240). Its caller is the emulator's platform layer
        # (c_emulator/rot_slow_clock.h) and no function in the model calls it,
        # which is the whole point: a caller inside the model would make the
        # timeout a function of retirement. Naming it here keeps the entry
        # point from depending on a `$[test]` property holding it live.
        --c-preserve watchdog_advance
        --c-preserve replay_test_direct_draw
        --c-preserve replay_test_mmio_draw
        --c-preserve replay_test_accepted_pet
        --c-preserve replay_test_rejected_pet
        --c-preserve enable_htif
        --c-preserve set_pc_reset_address
        --c-preserve generate_dts
        --c-preserve config_is_valid
        --c-preserve dtb_within_configured_pma_memory
        --c-preserve generate_canonical_isa_string
        --c-preserve string_of_exception
        # Preserve RVFI functions.
        --c-preserve rvfi_set_instr_packet
        --c-preserve rvfi_get_cmd
        --c-preserve rvfi_get_insn
        --c-preserve rvfi_get_v2_trace_size
        --c-preserve rvfi_get_v2_support_packet
        --c-preserve rvfi_get_exec_packet_v1
        --c-preserve rvfi_get_exec_packet_v2
        --c-preserve rvfi_get_mem_data
        --c-preserve rvfi_get_int_data
        --c-preserve rvfi_zero_exec_packet
        --c-preserve rvfi_halt_exec_packet
        --c-preserve print_instr_packet
        --c-preserve print_rvfi_exec
        --c-preserve rvfi_write
        --c-preserve rvfi_read
        --c-preserve rvfi_mem_exception
        --c-preserve rvfi_wX
        --c-preserve rvfi_trap
        # Preserve to_str functions.
        --c-preserve ptw_error_to_str
        # Input files.
        ${SAIL_MODULES}
        ${project_file}
)

add_custom_target(generated_sail_riscv_model DEPENDS ${c_model} ${c_model_header} ${schema_file})
install(FILES ${schema_file}
    DESTINATION ${CMAKE_INSTALL_DATADIR}/${CMAKE_PROJECT_NAME}
)
# Make schema location visible to c_emulator build.
set(schema_file "${schema_file}" PARENT_SCOPE)

############# JSON #############

# Generate JSON snippets file.
set(model_doc "sail_riscv_model.json")

sail_generated_command(
    STAMP "${CMAKE_CURRENT_BINARY_DIR}/json.stamp"
    DEPENDS ${sail_srcs} ${project_file}
    OUTPUTS "${CMAKE_CURRENT_BINARY_DIR}/${model_doc}"
    COMMENT "Building documentation JSON from Sail model"
    WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
    COMMAND
        ${SAIL_BIN}
        ${sail_common}
        # Generate JSON documentation file.
        --doc
        # Format to interpret comments as. You can also use 'asciidoc'
        # in which case it will interpret them as Markdown and output them
        # as Asciidoc, but there's a bug in the Sail compiler so it can't
        # parse the Markdown and it doesn't seem to output the comments
        # anyway.
        --doc-format identity
        # Don't pretty-print the JSON output. It's too big to be readable anyway.
        --doc-compact
        # Actually embed the code snippets in the JSON as plain text rather
        # than referencing them. The other option is base64.
        --doc-embed plain
        # Also embed the file:line locations for code. This allows hyperlinking
        # identifiers to their source code.
        --doc-embed-with-location
        # The directory that the JSON will be saved in.
        -o ${CMAKE_CURRENT_BINARY_DIR}
        # The name of the JSON file.
        --doc-bundle ${model_doc}
        # Input files.
        ${SAIL_MODULES}
        ${project_file}
)

add_custom_target(generated_sail_riscv_docs DEPENDS "${CMAKE_CURRENT_BINARY_DIR}/${model_doc}")

############# HTML #############

# Generate HTML tgz
set(model_html_tgz "sail_riscv_html.tgz")
set(model_html_out "html_docs")

sail_generated_command(
    STAMP "${CMAKE_CURRENT_BINARY_DIR}/html.stamp"
    DEPENDS ${sail_srcs} ${project_file}
    OUTPUTS "${CMAKE_CURRENT_BINARY_DIR}/${model_html_out}"
    COMMENT "Building HTML from Sail model"
    WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
    COMMAND
        ${SAIL_BIN}
        ${sail_common}
        # Generate HTML
        --html
        -o "${CMAKE_CURRENT_BINARY_DIR}/${model_html_out}"
        # Input files
        ${SAIL_MODULES}
        ${project_file}
)
# Create tgz with the build directory as working directory.
add_custom_command(
    DEPENDS "${CMAKE_CURRENT_BINARY_DIR}/${model_html_out}"
    OUTPUT ${model_html_tgz}
    VERBATIM
    COMMENT "Creating HTML tgz bundle"
    COMMAND
        ${CMAKE_COMMAND} -E tar cvfz ${model_html_tgz} ${model_html_out}
)

add_custom_target(generated_html_tgz DEPENDS ${model_html_tgz})
add_dependencies(generated_sail_riscv_docs generated_html_tgz)

############# Formal #############

# Theorem prover backends require compile time configuration. There is one
# configuration to generate for: RV32 is not a configuration of this model
# (core/xlen.sail), so what was a loop over both bases is one arm.
foreach (xlen IN ITEMS 64)
    set(config_file "${CMAKE_BINARY_DIR}/config/rv${xlen}d_v256_e${xlen}.json")
    # This name is used in a lot of places so it excludes the `_v256_e{xlen}`
    # for backwards compatibility.
    set(arch "rv${xlen}d")

    ############# SMT #############

    # Generate smtlib2 code from the Sail code.
    # A separate .smt2 file is created for each $property or $counterexample.
    # Since the true output files are unknown we need to manually
    # generate a file to indicate that we have run this command.
    set(smt_stamp_file "${CMAKE_CURRENT_BINARY_DIR}/smt_${arch}.stamp")
    sail_generated_command(
        STAMP "${smt_stamp_file}"
        DEPENDS ${sail_srcs} ${project_file} ${config_file}
        COMMENT "Building smtlib2 from Sail model (${arch})"
        WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
        COMMAND
            ${SAIL_BIN}
            ${sail_common}
            # Generate SMT files.
            --smt
            # The prefix of the output files.
            -o "${CMAKE_CURRENT_BINARY_DIR}/model"
            --config ${config_file}
            # Input files.
            ${SAIL_MODULES}
            ${project_file}
    )

    add_custom_target(generated_smt_${arch} DEPENDS ${smt_stamp_file})

    # Add a test for the SMT properties. Use --auto-smt is a bit
    # nicer than just running the generated SMT files through Z3
    # because Sail will convert counter-examples into nice Sail
    # values instead of raw SMT2. Or it will try to at least.
    # TODO: Currently we'll only test this on RV64D. It's quite
    # slow and there aren't any properties that depend on XLEN/FLEN
    # currently.
    if (arch STREQUAL rv64d)
        find_program(Z3_BIN "z3")
        add_test(
            NAME smt_properties_${arch}
            WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
            COMMAND
                ${Python3_EXECUTABLE}
                "${CMAKE_CURRENT_SOURCE_DIR}/run_smt_properties.py"
                --sail ${SAIL_BIN}
                --z3 "${Z3_BIN}"
                --stamp "${CMAKE_CURRENT_BINARY_DIR}/smt_properties_${arch}.emit.json"
                --out-prefix "${CMAKE_CURRENT_BINARY_DIR}/model"
                --work-dir "${CMAKE_CURRENT_SOURCE_DIR}"
                --project-file "${CMAKE_CURRENT_SOURCE_DIR}/${project_file}"
                --config "${config_file}"
                --
                ${sail_flags}
                # A memo of the test's own, which no command the build runs
                # writes, so that the test can run beside the build: Sail
                # rewrites its memo whole at exit, and two writers of one file
                # lose and tear each other's records.
                --memo-z3-path "${CMAKE_CURRENT_BINARY_DIR}/sail_smt_cache_properties"
                # Generate SMT files; the runner solves every emitted property
                # file freshly with Z3 in parallel.
                --smt
                # The prefix of the output files.
                -o "${CMAKE_CURRENT_BINARY_DIR}/model"
                --config ${config_file}
                # Input files.
                ${sail_srcs}
        )
    endif()

    ############# Rocq #############

    # Build Rocq (formerly Coq) definitions. The emission fixes every
    # configuration leaf into the term, so it reads the frozen profile's
    # primary composition rather than the configuration generated above:
    # R-05-019b's term is the frozen machine's, and the generated file differs
    # from the profile in leaves the term carries.
    set(rocq_config_file "${PROJECT_SOURCE_DIR}/config/verifiedos.json")
    sail_generated_command(
        STAMP "${CMAKE_CURRENT_BINARY_DIR}/rocq_${arch}.stamp"
        DEPENDS ${sail_srcs} ${project_file} ${rocq_config_file}
        OUTPUTS "${CMAKE_BINARY_DIR}/rocq/${arch}.v" "${CMAKE_BINARY_DIR}/rocq/${arch}_types.v"
        COMMENT "Building Rocq definitions from Sail model (${arch})"
        WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
        COMMAND
            ${SAIL_BIN}
            ${sail_common}
            --drocq-undef-axioms
            --rocq
            --rocq-lib riscv_extras
            --rocq-alt-modules "SailStdpp.Base SailStdpp.ConcurrencyInterfaceTypes SailStdpp.ConcurrencyInterface SailStdpp.ConcurrencyInterfaceBuiltins"
            --rocq-output-dir "${CMAKE_BINARY_DIR}/rocq"
            # The prefix of the output files.
            -o "${arch}"
            --config ${rocq_config_file}
            # Input files.
            ${SAIL_MODULES}
            ${project_file}
    )
    add_custom_command(
        DEPENDS build_rocq_common "${CMAKE_BINARY_DIR}/rocq/${arch}.v" "${CMAKE_BINARY_DIR}/rocq/${arch}_types.v"
        VERBATIM
        OUTPUT "${CMAKE_BINARY_DIR}/rocq/${arch}.vo" "${CMAKE_BINARY_DIR}/rocq/${arch}_types.vo"
        COMMENT "Building Rocq definitions from Sail model (${arch})"
        WORKING_DIRECTORY "${CMAKE_BINARY_DIR}/rocq"
        COMMAND
            rocq c
            -R . Riscv
            "${arch}_types.v"
        COMMAND
            rocq c
            -R . Riscv
            "${arch}.v"
    )
    add_custom_target(generated_rocq_${arch} DEPENDS "${CMAKE_BINARY_DIR}/rocq/${arch}.v")
    add_custom_target(build_rocq_${arch} DEPENDS "${CMAKE_BINARY_DIR}/rocq/${arch}.vo")
endforeach()
