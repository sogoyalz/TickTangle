#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>

// One local document, no server, persistent web store, or script bridge.
@interface Replay : NSObject <NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate>
@property(strong) NSWindow *window;
@property(strong) WKWebView *web;
@property(strong) NSURL *page;
@property BOOL testing;
@end

@implementation Replay
- (void)fail:(NSString *)reason {
    if (self.testing) { NSLog(@"%@", reason); exit(1); }
    NSAlert *alert = [NSAlert new];
    alert.messageText = reason;
    [alert runModal];
}

- (void)applicationDidFinishLaunching:(NSNotification *)note {
    self.testing = [NSProcessInfo.processInfo.arguments containsObject:@"--self-test"];
    self.page = [NSBundle.mainBundle URLForResource:@"Replay" withExtension:@"html"];
    if (!self.page) { [self fail:@"Missing replay resources. Reinstall TickTangle."]; [NSApp terminate:nil]; return; }
    NSMenu *bar = [NSMenu new];
    for (NSString *name in @[@"TickTangle", @"Edit", @"Window"]) {
        NSMenu *menu = [[NSMenu alloc] initWithTitle:name];
        [bar addItemWithTitle:name action:nil keyEquivalent:@""].submenu = menu;
        if ([name isEqual:@"TickTangle"]) {
            [menu addItemWithTitle:@"About TickTangle" action:@selector(orderFrontStandardAboutPanel:) keyEquivalent:@""];
            [menu addItemWithTitle:@"Hide TickTangle" action:@selector(hide:) keyEquivalent:@"h"];
            [menu addItemWithTitle:@"Quit TickTangle" action:@selector(terminate:) keyEquivalent:@"q"];
        } else if ([name isEqual:@"Edit"]) {
            [menu addItemWithTitle:@"Undo" action:@selector(undo:) keyEquivalent:@"z"];
            [menu addItemWithTitle:@"Cut" action:@selector(cut:) keyEquivalent:@"x"];
            [menu addItemWithTitle:@"Copy" action:@selector(copy:) keyEquivalent:@"c"];
            [menu addItemWithTitle:@"Paste" action:@selector(paste:) keyEquivalent:@"v"];
            [menu addItemWithTitle:@"Select All" action:@selector(selectAll:) keyEquivalent:@"a"];
        } else {
            [menu addItemWithTitle:@"Minimize" action:@selector(performMiniaturize:) keyEquivalent:@"m"];
            [menu addItemWithTitle:@"Close" action:@selector(performClose:) keyEquivalent:@"w"];
        }
    }
    NSApp.mainMenu = bar;
    WKWebViewConfiguration *config = [WKWebViewConfiguration new];
    config.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
    self.web = [[WKWebView alloc] initWithFrame:NSZeroRect configuration:config];
    self.web.navigationDelegate = self;
    self.web.UIDelegate = self;
    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0,0,1220,780)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable |
                  NSWindowStyleMaskResizable backing:NSBackingStoreBuffered defer:NO];
    self.window.releasedWhenClosed = NO;
    self.window.title = @"TickTangle — Synthetic Replay";
    self.window.contentView = self.web;
    [self.window center];
    if (!self.testing) [self.window makeKeyAndOrderFront:nil];
    NSString *html = [NSString stringWithContentsOfURL:self.page encoding:NSUTF8StringEncoding error:nil];
    if (!html) { [self fail:@"Cannot read the bundled replay."]; [NSApp terminate:nil]; return; }
    // Install remote request blocking before loading any content.
    NSString *rules = @"[{\"trigger\":{\"url-filter\":\"^[a-z]+://\"},\"action\":{\"type\":\"block\"}}]";
    [[WKContentRuleListStore defaultStore] compileContentRuleListForIdentifier:@"Offline"
        encodedContentRuleList:rules completionHandler:^(WKContentRuleList *list, NSError *error) {
            if (!list || error) { [self fail:@"Cannot initialize offline protection."]; return; }
            [self.web.configuration.userContentController addContentRuleList:list];
            [self.web loadHTMLString:html baseURL:nil];
        }];
    if (self.testing) dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 30*NSEC_PER_SEC),
        dispatch_get_main_queue(), ^{ [self fail:@"Replay startup timeout"]; });
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender { return YES; }

- (void)webView:(WKWebView *)web decidePolicyForNavigationAction:(WKNavigationAction *)action
 decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    NSURL *url = action.request.URL;
    if (action.shouldPerformDownload && [url.scheme isEqual:@"blob"] && action.sourceFrame.mainFrame) {
        decide(WKNavigationActionPolicyDownload);
    } else {
        BOOL local = action.targetFrame.mainFrame && [url.scheme isEqual:@"about"] && [url.absoluteString hasPrefix:@"about:blank"];
        decide(local ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
    }
}

- (void)webView:(WKWebView *)web runOpenPanelWithParameters:(WKOpenPanelParameters *)params
 initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(NSArray<NSURL *> *))done {
    if (!frame.mainFrame) { done(nil); return; }
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.canChooseDirectories = NO;
    panel.allowsMultipleSelection = params.allowsMultipleSelection;
    [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse result){
        done(result == NSModalResponseOK ? panel.URLs : nil);
    }];
}

- (void)webView:(WKWebView *)web navigationAction:(WKNavigationAction *)action didBecomeDownload:(WKDownload *)download {
    download.delegate = self;
}
- (void)download:(WKDownload *)download decideDestinationUsingResponse:(NSURLResponse *)response
 suggestedFilename:(NSString *)name completionHandler:(void (^)(NSURL *))done {
    NSSavePanel *panel = [NSSavePanel savePanel];
    panel.nameFieldStringValue = name.lastPathComponent;
    [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse result){
        if (result != NSModalResponseOK) { done(nil); return; }
        if ([NSFileManager.defaultManager fileExistsAtPath:panel.URL.path]) {
            done(nil);
            [self fail:@"Choose a new filename to preserve your existing file."];
        } else done(panel.URL);
    }];
}
- (void)download:(WKDownload *)download didFailWithError:(NSError *)error resumeData:(NSData *)data {
    if (error.code != NSURLErrorCancelled) [self fail:@"Export failed. Check the destination and available space."];
}
- (void)webView:(WKWebView *)web didFailProvisionalNavigation:(WKNavigation *)nav withError:(NSError *)error {
    [self fail:@"Could not open the bundled replay."];
}
- (void)webView:(WKWebView *)web didFailNavigation:(WKNavigation *)nav withError:(NSError *)error {
    [self fail:@"Could not load the bundled replay."];
}
- (void)webViewWebContentProcessDidTerminate:(WKWebView *)web {
    [self fail:@"Replay stopped unexpectedly. Restart TickTangle to reset the session."];
}
- (void)webView:(WKWebView *)web didFinishNavigation:(WKNavigation *)nav {
    if (!self.testing) return;
    NSString *check = @"(()=>{const el=id=>document.getElementById(id);"
        @"if(el('sessionName').textContent!=='Opening bell')return false;"
        @"el('session').click();document.querySelector('[data-id=burst]').click();"
        @"const before=el('counter').textContent;el('next').click();"
        @"return before!==el('counter').textContent && el('sessionName').textContent==='Queue burst' && "
        @"document.querySelectorAll('script[src]').length===0})()";
    [web evaluateJavaScript:check completionHandler:^(id value,NSError *error){
        if (error || ![value isEqual:@YES]) [self fail:@"Synthetic replay interaction failed"];
        puts("Packaged WebKit replay passed");
        [NSApp terminate:nil];
    }];
}
@end

int main(void) {
    @autoreleasepool {
        Replay *delegate = [Replay new];
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        NSApp.delegate = delegate;
        [NSApp run];
    }
    return 0;
}
