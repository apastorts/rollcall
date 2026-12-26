#import "Scanner.h"
#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>

@interface PageController : UIViewController <WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler>
@end

/// Tells the app how far the green header reaches, and whether the page below it is dark.
static NSString *const watchHeader = @"(() => {"
    "const tell = () => webkit.messageHandlers.header.postMessage({"
    "  bottom: document.querySelector('.field').getBoundingClientRect().bottom,"
    "  dark: getComputedStyle(document.documentElement).colorScheme.includes('dark') || document.getElementById('scrim').getClientRects().length > 0 });"
    "addEventListener('scroll', tell, { passive: true }); addEventListener('resize', tell);"
    "matchMedia('(prefers-color-scheme: dark)').addEventListener('change', tell);"
    "new MutationObserver(tell).observe(document.documentElement, { attributes: true });"
    "new MutationObserver(tell).observe(document.getElementById('scrim'), { attributes: true });"
    "tell(); })()";

@implementation PageController {
    WKWebView *web;
    UILabel *message;
    dispatch_queue_t worker; // Python calls, one at a time
    BOOL ready, darkClock;
}

- (void)viewDidLoad {
    [super viewDidLoad];
    worker = dispatch_queue_create("rollcall.python", DISPATCH_QUEUE_SERIAL);
    UIColor *field = [UIColor colorNamed:@"Field"];
    self.view.backgroundColor = field;

    message = [[UILabel alloc] initWithFrame:CGRectInset(self.view.bounds, 32, 32)];
    message.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    message.text = @"Starting the scanner";
    message.textColor = [UIColor colorWithRed:.95 green:.98 blue:.96 alpha:1];
    message.font = [UIFont preferredFontForTextStyle:UIFontTextStyleBody];
    message.textAlignment = NSTextAlignmentCenter;
    message.numberOfLines = 0;
    [self.view addSubview:message];

    WKWebViewConfiguration *setup = [WKWebViewConfiguration new];
    [setup.userContentController addScriptMessageHandler:self name:@"header"];
    [setup.userContentController addUserScript:[[WKUserScript alloc] initWithSource:watchHeader injectionTime:WKUserScriptInjectionTimeAtDocumentEnd forMainFrameOnly:YES]];
    web = [[WKWebView alloc] initWithFrame:self.view.bounds configuration:setup];
    web.autoresizingMask = message.autoresizingMask;
    web.navigationDelegate = self;
    web.UIDelegate = self;
    web.backgroundColor = field;
    web.scrollView.backgroundColor = field;
    web.scrollView.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentNever; // the page leaves room for the notch itself
    web.hidden = YES;
    [self.view addSubview:web];

    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(cameBack) name:UIApplicationWillEnterForegroundNotification object:nil];
    NSString *problem = [Scanner begin];
    if (problem) return [self showProblem:problem];
    BOOL demo = [NSProcessInfo.processInfo.arguments containsObject:@"--demo"];
    dispatch_async(worker, ^{
        NSString *url = [Scanner startDemo:demo];
        dispatch_async(dispatch_get_main_queue(), ^{
            if (!url) return [self showProblem:@""];
            self->ready = YES;
            [self open:url];
        });
    });
}

- (UIStatusBarStyle)preferredStatusBarStyle { return darkClock ? UIStatusBarStyleDarkContent : UIStatusBarStyleLightContent; }

/// The clock is white over the green header and dark over a light page.
- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)message {
    UIEdgeInsets room = self.view.safeAreaInsets;
    BOOL besideThePage = room.top < 20 && room.right > 60 && self.view.bounds.size.width < 600; // a closed iPhone Duo has its clock lower down, on the right
    BOOL dark = ![message.body[@"dark"] boolValue] && [message.body[@"bottom"] doubleValue] < (besideThePage ? 110 : 35);
    if (dark == darkClock) return;
    darkClock = dark;
    [self setNeedsStatusBarAppearanceUpdate];
}

- (void)open:(NSString *)url { [web loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:url]]]; }
- (void)showProblem:(NSString *)text { message.text = [@"Rollcall could not start its scanner.\n\n" stringByAppendingString:text]; }

/// iOS closes our connection while the app sleeps, so check it and start again if needed.
- (void)cameBack {
    if (!ready) return;
    dispatch_async(worker, ^{
        NSString *url = [Scanner ensure];
        if (url.length) dispatch_async(dispatch_get_main_queue(), ^{ [self open:url]; });
    });
}

- (void)webView:(WKWebView *)view didFinishNavigation:(WKNavigation *)navigation { web.hidden = NO; }
- (void)webViewWebContentProcessDidTerminate:(WKWebView *)view { [view reload]; }

- (void)openOutside:(NSURL *)url {
    if ([@[@"http", @"https"] containsObject:url.scheme.lowercaseString]) [UIApplication.sharedApplication openURL:url options:@{} completionHandler:nil];
}

- (void)webView:(WKWebView *)view decidePolicyForNavigationAction:(WKNavigationAction *)action decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    NSURL *url = action.request.URL;
    if (![url.host isEqualToString:@"127.0.0.1"]) {
        decide(WKNavigationActionPolicyCancel);
        return [self openOutside:url];
    }
    BOOL list = [url.path isEqualToString:@"/api/devices.csv"];
    decide(list ? WKNavigationActionPolicyCancel : WKNavigationActionPolicyAllow);
    if (list) [self shareCsv];
}

- (WKWebView *)webView:(WKWebView *)view createWebViewWithConfiguration:(WKWebViewConfiguration *)configuration forNavigationAction:(WKNavigationAction *)action windowFeatures:(WKWindowFeatures *)features {
    [self openOutside:action.request.URL];
    return nil;
}

- (void)shareCsv {
    dispatch_async(worker, ^{
        NSString *path = [Scanner saveCsv];
        if (path) dispatch_async(dispatch_get_main_queue(), ^{
            UIActivityViewController *share = [[UIActivityViewController alloc] initWithActivityItems:@[[NSURL fileURLWithPath:path]] applicationActivities:nil];
            share.popoverPresentationController.sourceView = self.view; // iPad shows it as a bubble
            share.popoverPresentationController.sourceRect = CGRectMake(CGRectGetMidX(self.view.bounds), CGRectGetMidY(self.view.bounds), 1, 1);
            share.popoverPresentationController.permittedArrowDirections = 0;
            [self presentViewController:share animated:YES completion:nil];
        });
    });
}

@end

@interface SceneDelegate : UIResponder <UIWindowSceneDelegate>
@property (strong, nonatomic) UIWindow *window;
@end

@implementation SceneDelegate
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options {
    self.window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    static PageController *page; // Python starts once, so the page lives as long as the app
    if (!page) page = [PageController new];
    self.window.rootViewController = page;
    [self.window makeKeyAndVisible];
}
@end

@interface AppDelegate : UIResponder <UIApplicationDelegate>
@end

@implementation AppDelegate
@end

int main(int argc, char *argv[]) {
    @autoreleasepool { return UIApplicationMain(argc, argv, nil, NSStringFromClass(AppDelegate.class)); }
}
