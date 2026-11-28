// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "ChatGPTShareExporter",
    platforms: [.macOS(.v13)],
    products: [.executable(name: "ChatGPTShareExporter", targets: ["ChatGPTShareExporter"])],
    targets: [.executableTarget(name: "ChatGPTShareExporter")]
)
