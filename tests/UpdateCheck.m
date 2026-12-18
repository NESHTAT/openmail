// Standalone Sparkle test driver. The mail client is never the relaunch target.
#import <AppKit/AppKit.h>
#import <Sparkle/Sparkle.h>

@interface UpdateCheck : NSObject <NSApplicationDelegate, SPUUserDriver>
@property(nonatomic, strong) SPUUpdater *updater;
@end

@implementation UpdateCheck
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
  NSString *directory = NSBundle.mainBundle.bundlePath.stringByDeletingLastPathComponent;
  NSBundle *target =
      [NSBundle bundleWithPath:[directory stringByAppendingPathComponent:@"OpenMail.app"]];
  NSString *expected = NSProcessInfo.processInfo.environment[@"CHECK_TARGET"];
  if (![target.bundleIdentifier isEqual:@"ru.neshtat.openmail"] ||
      ![target.bundlePath.stringByResolvingSymlinksInPath
          isEqual:expected.stringByResolvingSymlinksInPath])
    exit(2);
  self.updater = [[SPUUpdater alloc] initWithHostBundle:target
                                      applicationBundle:NSBundle.mainBundle
                                             userDriver:self
                                               delegate:nil];
  NSError *error = nil;
  if (![self.updater startUpdater:&error]) {
    NSLog(@"Cannot start Sparkle: %@", error);
    exit(3);
  }
  [self.updater checkForUpdates];
}
- (void)showUpdateFoundWithAppcastItem:(SUAppcastItem *)item
                                 state:(SPUUserUpdateState *)state
                                 reply:(void (^)(SPUUserUpdateChoice))reply {
  NSDictionary *env = NSProcessInfo.processInfo.environment;
  if (![item.versionString isEqual:env[@"CHECK_BUILD"]] ||
      ![item.fileURL.absoluteString isEqual:env[@"CHECK_URL"]])
    exit(4);
  NSLog(@"Found build %@ in the signed feed", item.versionString);
  reply(SPUUserUpdateChoiceInstall);
}
- (void)showDownloadDidStartExtractingUpdate {
  NSLog(@"Extracting verified update");
}
- (void)showReadyToInstallAndRelaunch:(void (^)(SPUUserUpdateChoice))reply {
  NSLog(@"Installing in temporary directory");
  reply(SPUUserUpdateChoiceInstall);
}
- (void)showUpdaterError:(NSError *)error acknowledgement:(void (^)(void))ack {
  NSLog(@"Sparkle error: %@", error);
  exit(5);
}
- (void)showUpdateNotFoundWithError:(NSError *)error acknowledgement:(void (^)(void))ack {
  NSLog(@"No update: %@", error);
  exit(6);
}
- (void)showUpdatePermissionRequest:(SPUUpdatePermissionRequest *)request
                              reply:(void (^)(SUUpdatePermissionResponse *))reply {
  exit(7);
}
- (void)showUserInitiatedUpdateCheckWithCancellation:(void (^)(void))cancel {
}
- (void)showUpdateReleaseNotesWithDownloadData:(SPUDownloadData *)data {
}
- (void)showUpdateReleaseNotesFailedToDownloadWithError:(NSError *)error {
}
- (void)showDownloadInitiatedWithCancellation:(void (^)(void))cancel {
}
- (void)showDownloadDidReceiveExpectedContentLength:(uint64_t)length {
}
- (void)showDownloadDidReceiveDataOfLength:(uint64_t)length {
}
- (void)showExtractionReceivedProgress:(double)progress {
}
- (void)showInstallingUpdateWithApplicationTerminated:(BOOL)terminated
                          retryTerminatingApplication:(void (^)(void))retry {
}
- (void)showUpdateInstalledAndRelaunched:(BOOL)relaunched acknowledgement:(void (^)(void))ack {
  ack();
}
- (void)dismissUpdateInstallation {
}
@end

int main(int argc, const char *argv[]) {
  @autoreleasepool {
    if (argc != 2 || strcmp(argv[1], "--check"))
      return 0;
    NSApplication *app = NSApplication.sharedApplication;
    UpdateCheck *driver = [UpdateCheck new];
    app.delegate = driver;
    [app run];
  }
  return 0;
}
