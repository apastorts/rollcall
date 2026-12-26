import XCTest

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

    func testDemoShowsEveryDevice() throws {
        let app = open(["--demo"], waitFor: "23 devices on your network")
        sleep(3)
        if let path = ProcessInfo.processInfo.environment["SHOT"] {
            try XCUIScreen.main.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: path))
        }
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
