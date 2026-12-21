add_llvm_component_library(LLVMPI32V2Desc
  PI32V2InstPrinter.cpp
  PI32V2MCTargetDesc.cpp

  LINK_COMPONENTS
  MC
  Support
  TargetParser
  PI32V2Info

  ADD_TO_COMPONENT
  PI32V2
  )
