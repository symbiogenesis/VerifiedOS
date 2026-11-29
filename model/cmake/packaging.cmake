# Miscellaneous installation

# https://lintian.debian.org/tags/non-standard-dir-perm
set(CMAKE_INSTALL_DEFAULT_DIRECTORY_PERMISSIONS
    OWNER_READ OWNER_WRITE OWNER_EXECUTE
    GROUP_READ GROUP_EXECUTE
    WORLD_READ WORLD_EXECUTE
)

# https://lintian.debian.org/tags/no-copyright-file
install(FILES "${CMAKE_SOURCE_DIR}/LICENCE"
    DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/${CMAKE_PROJECT_NAME}"
    RENAME "copyright"
)
install(FILES "${CMAKE_SOURCE_DIR}/dependencies/softfloat/berkeley-softfloat-3/COPYING.txt"
    DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/${CMAKE_PROJECT_NAME}"
    RENAME "Berkeley-SoftFloat-LICENSE.txt"
)
install(FILES "${CMAKE_SOURCE_DIR}/dependencies/CLI11/LICENSE"
    DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/${CMAKE_PROJECT_NAME}"
    RENAME "CLI11-LICENSE.txt"
)
install(FILES "${CMAKE_SOURCE_DIR}/dependencies/elfio/LICENSE.txt"
    DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/${CMAKE_PROJECT_NAME}"
    RENAME "ELFIO-LICENSE.txt"
)
install(FILES "${CMAKE_SOURCE_DIR}/dependencies/jsoncons/LICENSE"
    DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/${CMAKE_PROJECT_NAME}"
    RENAME "JSONCONS-LICENSE.txt"
)
install(FILES "${CMAKE_SOURCE_DIR}/dependencies/asio/COPYING"
    DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/${CMAKE_PROJECT_NAME}"
    RENAME "ASIO-COPYRIGHT.txt"
)
# Don't rename this file since it is referred to by name in the
# asio/COPYING file.
install(FILES "${CMAKE_SOURCE_DIR}/dependencies/asio/LICENSE_1_0.txt"
    DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/${CMAKE_PROJECT_NAME}"
)
