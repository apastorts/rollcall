import XCTest

/// Takes a picture of every screen that is on. A folding iPhone has two.
@MainActor func picture(_ name: String) throws {
    guard let path = ProcessInfo.processInfo.environment["SHOT"] else { return }
    for (number, screen) in XCUIScreen.screens.enumerated() {
        try screen.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: "\(path)-\(name)-\(number).png"))
    }
}

/// Opens the app on an iPhone simulator.
final class AppTest: XCTestCase {
    private func open(_ arguments: [String], waitFor text: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = arguments
        app.launch()
        let summary = app.webViews.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", text)).firstMatch
        XCTAssertTrue(summary.waitForExistence(timeout: 120), app.debugDescription)
        return app
    }

    @MainActor func testDemoShowsEveryDevice() throws {
        let app = open(["--demo"], waitFor: "23 devices on your network")
        sleep(3)
        try picture("phone")
        XCUIDevice.shared.press(.home)
        sleep(3)
        app.activate()
        XCTAssertTrue(app.webViews.staticTexts.matching(NSPredicate(format: "label CONTAINS '23 devices'")).firstMatch.waitForExistence(timeout: 20))
    }

    func testRealScanFinishes() {
        let app = open([], waitFor: "on your network, checked")
        XCTAssertTrue(app.webViews.staticTexts.matching(NSPredicate(format: "label CONTAINS 'this phone'")).firstMatch.exists, app.debugDescription)
    }
}

/// Closes, opens and turns an iPhone Duo while the app is running.
final class FoldTest: XCTestCase {
    @MainActor func testFollowsTheFold() throws {
        let hinge = try XCTUnwrap(XCUIDevice.shared.hinge, "this phone does not fold")
        let app = XCUIApplication()
        app.launchArguments = ["--demo"]
        let web = app.webViews.firstMatch, scan = app.webViews.buttons["Scan network"]
        let summary = app.webViews.staticTexts.matching(NSPredicate(format: "label CONTAINS '23 devices'")).firstMatch
        var notes = ""

        func look(_ name: String) throws {
            sleep(4) // the first picture after folding can be an old one
            try picture(name)
            notes += "\(name): hinge \(hinge.angle), window \(app.windows.firstMatch.frame), page \(web.frame), scan button \(scan.frame)\n"
            if let path = ProcessInfo.processInfo.environment["SHOT"] { try notes.write(toFile: path + "-notes.txt", atomically: true, encoding: .utf8) }
            XCTAssertTrue(summary.waitForExistence(timeout: 20), name)
        }

        app.launch()
        XCTAssertTrue(summary.waitForExistence(timeout: 120), app.debugDescription)
        try look("start")
        let first = web.frame.width
        let opens = first < 600 // starts closed, or already open
        hinge.angle = opens ? .pi : 0
        try look(opens ? "open" : "closed")
        XCTAssertNotEqual(web.frame.width, first, "the page did not change size with the phone")
        hinge.angle = opens ? 0 : .pi
        try look(opens ? "closed" : "open")
        XCTAssertEqual(web.frame.width, first, accuracy: 1)
    }
}
