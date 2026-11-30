option(SIL_REQUIRE_RUNTIME_DEPS "Require the complete ECU runtime build" ON)

set(SIL_RUNTIME_DEP_REQUIRED)
if(SIL_REQUIRE_RUNTIME_DEPS)
    set(SIL_RUNTIME_DEP_REQUIRED REQUIRED)
else()
    message(WARNING "REDUCED UNIT BUILD: missing runtime dependencies may exclude Execution Manager, manifest tests and SOME/IP processes. This is not runtime build verification.")
endif()

# Keep the approved local sysroot; never silently substitute host Boost headers.
find_path(SIL_BOOST_INCLUDE NAMES boost/property_tree/json_parser.hpp
    PATHS "${CMAKE_SOURCE_DIR}/third_party/boost-root/usr/include"
    NO_DEFAULT_PATH NO_CACHE ${SIL_RUNTIME_DEP_REQUIRED})
find_package(vsomeip3 CONFIG ${SIL_RUNTIME_DEP_REQUIRED}
    PATHS "${CMAKE_SOURCE_DIR}/third_party/vsomeip" NO_DEFAULT_PATH)
