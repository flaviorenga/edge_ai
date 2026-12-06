cmake_minimum_required(VERSION 3.22)

#
# This file is generated only once,
# and is not re-generated if converter is called multiple times.
#
# User is free to modify the file as much as necessary
#

# Setup compiler settings
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS ON)


# Define the build type
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE "Debug")
endif()

# Set the project name
set(CMAKE_PROJECT_NAME s13_ADC_mic_DMA_FIR_AE)

# Enable compile command to ease indexing with e.g. clangd
set(CMAKE_EXPORT_COMPILE_COMMANDS TRUE)

# Core project settings
project(${CMAKE_PROJECT_NAME})
message("Build type: " ${CMAKE_BUILD_TYPE})

# Enable CMake support for ASM and C languages
enable_language(C ASM)

# Create an executable object type
add_executable(${CMAKE_PROJECT_NAME})

# Add STM32CubeMX generated sources
add_subdirectory(cmake/stm32cubemx)

# Link directories setup
target_link_directories(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user defined library search paths
)

# Add sources to executable
target_sources(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user sources here
    Middlewares/Third_Party/CMSIS-DSP/Source/FilteringFunctions/arm_fir_decimate_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/FilteringFunctions/arm_fir_decimate_init_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/TransformFunctions/arm_rfft_fast_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/TransformFunctions/arm_cfft_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/TransformFunctions/arm_cfft_radix8_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/MatrixFunctions/arm_mat_vec_mult_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/TransformFunctions/arm_rfft_fast_init_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/TransformFunctions/arm_cfft_init_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/TransformFunctions/arm_bitreversal2.c
    Middlewares/Third_Party/CMSIS-DSP/Source/CommonTables/arm_common_tables.c
    Middlewares/Third_Party/CMSIS-DSP/Source/CommonTables/arm_const_structs.c
    Middlewares/Third_Party/CMSIS-DSP/Source/MatrixFunctions/arm_mat_init_f32.c
    AI/App/ae_fan.c
    AI/App/ae_fan_data.c
)

# Optimize the hot DSP sources only, the rest stays Debug -O0
set_source_files_properties(
    Middlewares/Third_Party/CMSIS-DSP/Source/FilteringFunctions/arm_fir_decimate_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/TransformFunctions/arm_rfft_fast_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/TransformFunctions/arm_cfft_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/TransformFunctions/arm_cfft_radix8_f32.c
    Middlewares/Third_Party/CMSIS-DSP/Source/MatrixFunctions/arm_mat_vec_mult_f32.c
    PROPERTIES COMPILE_OPTIONS "-O3"
)

# Add include paths
target_include_directories(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user defined include paths
    Middlewares/Third_Party/CMSIS-DSP/Include
    Middlewares/Third_Party/CMSIS-DSP/PrivateInclude
    ${CMAKE_SOURCE_DIR}/../../models
    AI/Inc
    AI/App
)

# Add project symbols (macros)
target_compile_definitions(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user defined symbols
)

# Remove wrong libob.a library dependency when using cpp files
list(REMOVE_ITEM CMAKE_C_IMPLICIT_LINK_LIBRARIES ob)

# Add linked libraries
target_link_libraries(${CMAKE_PROJECT_NAME}
    stm32cubemx

    # Add user defined libraries
    ${CMAKE_SOURCE_DIR}/AI/Lib/NetworkRuntime1210_CM33_GCC.a
)

# Float numbers in snprintf (newlib nano leaves them out by default)
target_link_options(${CMAKE_PROJECT_NAME} PRIVATE -u _printf_float)
