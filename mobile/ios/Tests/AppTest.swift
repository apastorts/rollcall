import XCTest

/// Takes a picture of the app, on whichever screen it is.
@MainActor func picture(_ app: XCUIApplication, _ name: String) throws {
    guard let path = ProcessInfo.processInfo.environment["SHOT"] else { return }
    try app.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: "\(path)-\(name).png"))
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
        try picture(app, "phone")
        XCUIDevice.shared.press(.home)
        sleep(3)
        app.activate()
        XCTAssertTrue(app.webViews.staticTexts.matching(NSPredicate(format: "label CONTAINS '23 devices'")).firstMatch.waitForExistence(timeout: 20))
    }

    /// The page must be as wide after typing as before. iOS zooms in on small text boxes and does not zoom out again.
    @MainActor func testRenamingDoesNotZoom() throws {
        let app = open(["--demo"], waitFor: "23 devices on your network")
        let scan = app.webViews.buttons["Scan network"], before = scan.frame.width
        app.webViews.buttons.matching(NSPredicate(format: "label CONTAINS 'router'")).firstMatch.tap()
        app.webViews.buttons["Rename"].tap()
        let box = app.webViews.textFields["Name"]
        XCTAssertTrue(box.waitForExistence(timeout: 10), app.debugDescription)
        box.tap()
        box.typeText("Hall")
        app.webViews.buttons["Save"].tap()
        sleep(2)
        app.webViews.buttons["Close details"].tap()
        sleep(2)
        try picture(app, "renamed")
        XCTAssertEqual(scan.frame.width, before, accuracy: 1, "the page stayed zoomed in")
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
            try picture(app, name)
            notes += "\(name): hinge \(hinge.angle), window \(app.windows.firstMatch.frame), page \(web.frame), scan button \(scan.frame)\n"
            if let path = ProcessInfo.processInfo.environment["SHOT"] { try notes.write(toFile: path + "-notes.txt", atomically: true, encoding: .utf8) }
            XCTAssertTrue(summary.waitForExistence(timeout: 20), name)
        }

        func open(_ device: String) {
            app.webViews.buttons.matching(NSPredicate(format: "label CONTAINS %@", device)).firstMatch.tap()
        }

        hinge.angle = 0
        app.launch()
        XCTAssertTrue(summary.waitForExistence(timeout: 120), app.debugDescription)
        try look("closed")
        let closed = web.frame.width

        hinge.angle = .pi
        try look("open")
        XCTAssertGreaterThan(web.frame.width, closed, "the page did not grow when the phone opened")
        open("homeassistant")
        try look("open-details")
        XCUIDevice.shared.orientation = .landscapeLeft
        try look("turned-details")
        XCUIDevice.shared.orientation = .portrait

        hinge.angle = 0
        try look("closed-details")
        XCTAssertEqual(web.frame.width, closed, accuracy: 1)
    }
}
