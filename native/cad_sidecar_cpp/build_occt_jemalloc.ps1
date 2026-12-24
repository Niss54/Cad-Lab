# Reproducible custom build script for OpenCASCADE 8.0.x (V8_0_1) + jemalloc allocator
# Keeps source and build artifacts OUTSIDE the Git repo ($env:USERPROFILE\occt-build).
param(
  [string]$OcctRoot = "$env:USERPROFILE\occt-build",
  [string]$Tag = "V8_0_1",
  [string]$InstallDir = "$env:USERPROFILE\occt-install",
  [int]$Jobs = [Environment]::ProcessorCount
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OcctRoot | Out-Null
$SrcDir = Join-Path $OcctRoot "OCCT"
$BuildDir = Join-Path $OcctRoot "build"

if (-not (Test-Path $SrcDir)) {
  Write-Host "Cloning OpenCASCADE $Tag (shallow) into $SrcDir..."
  git clone --depth 1 --branch $Tag https://github.com/Open-Cascade-SAS/OCCT.git $SrcDir
}

Write-Host "Configuring OCCT $Tag (headless modeling + data exchange + USE_MMGR_TYPE=JEMALLOC)..."
cmake -S $SrcDir -B $BuildDir -G Ninja `
  -DCMAKE_BUILD_TYPE=Release `
  -DCMAKE_INSTALL_PREFIX="$InstallDir" `
  -DUSE_MMGR_TYPE=JEMALLOC `
  -DUSE_TK=OFF `
  -DUSE_FREETYPE=OFF `
  -DUSE_FREEIMAGE=OFF `
  -DUSE_FFMPEG=OFF `
  -DUSE_VTK=OFF `
  -DUSE_OPENGL=OFF `
  -DBUILD_MODULE_Draw=OFF `
  -DBUILD_MODULE_Visualization=OFF `
  -DBUILD_MODULE_ApplicationFramework=OFF `
  -DBUILD_MODULE_DataExchange=ON `
  -DBUILD_MODULE_ModelingAlgorithms=ON `
  -DBUILD_MODULE_ModelingData=ON `
  -DBUILD_MODULE_FoundationClasses=ON

Write-Host "Building OCCT $Tag with $Jobs parallel jobs..."
cmake --build $BuildDir --parallel $Jobs
cmake --install $BuildDir
Write-Host "OCCT installed to $InstallDir. Build cad_sidecar with: cmake -S native/cad_sidecar_cpp -B native/cad_sidecar_cpp/build -DENABLE_OCCT=ON -DOpenCASCADE_DIR=$InstallDir/cmake"
