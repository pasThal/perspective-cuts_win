// swift-tools-version: 6.0

// Perspective Cuts — Windows fork.
// Originally created by Taylor Arndt — https://github.com/taylorarndt/perspective-cuts
// Windows fork: https://github.com/pasThal/perspective-cuts_win
//
// This fork builds on Windows. The macOS-only signing and installation
// commands have been removed entirely. The remaining commands
// (compile, validate, actions) run on any platform Swift supports.

import PackageDescription

let package = Package(
    name: "perspective-cuts",
    dependencies: [
        .package(url: "https://github.com/apple/swift-argument-parser.git", from: "1.3.0"),
    ],
    targets: [
        .executableTarget(
            name: "perspective-cuts",
            dependencies: [
                .product(name: "ArgumentParser", package: "swift-argument-parser"),
            ],
            resources: [.process("Resources")]
        ),
    ]
)
