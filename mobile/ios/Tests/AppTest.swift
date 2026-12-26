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

        func check(_ name: String) throws {
            sleep(4)
            XCTAssertTrue(app.webViews.staticTexts.matching(NSPredicate(format: "label CONTAINS '23 devices'")).firstMatch.waitForExistence(timeout: 20), name)
            print("FOLD \(name): window \(app.windows.firstMatch.frame), page \(web.frame), scan button \(scan.frame)")
            XCTAssertTrue(app.windows.firstMatch.frame.contains(scan.frame), "\(name): the scan button is cut off")
            XCTAssertTrue(scan.isHittable, name)
            try picture(name)
        }

        hinge.angle = 0
        app.launch()
        XCTAssertTrue(app.webViews.staticTexts.matching(NSPredicate(format: "label CONTAINS '23 devices'")).firstMatch.waitForExistence(timeout: 120), app.debugDescription)
        try check("closed")
        let closed = web.frame.width

        hinge.angle = .pi
        try check("open")
        XCTAssertGreaterThan(web.frame.width, closed, "the page did not grow when the phone opened")
        app.webViews.buttons.matching(NSPredicate(format: "label CONTAINS 'ubuntu-server'")).firstMatch.tap()
        sleep(2)
        try picture("open-details")

        XCUIDevice.shared.orientation = .landscapeLeft
        sleep(3)
        try picture("turned-details")
        XCUIDevice.shared.orientation = .portrait
        hinge.angle = 0
        sleep(4)
        try picture("closed-details")
    }
}
