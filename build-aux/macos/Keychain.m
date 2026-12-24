// This small program retains its signing identity across ad-hoc app builds.
// Only the running app or its staged replacement may send requests over pipes.
#import <Foundation/Foundation.h>
#import <Security/Security.h>
#include <libproc.h>
#include <unistd.h>

static BOOL allowedParent(void) {
    pid_t parent = getppid();
    char path[PROC_PIDPATHINFO_MAXSIZE];
    if (proc_pidpath(parent, path, sizeof(path)) <= 0) return NO;
    NSString *suffix = @"PodFlow.app/Contents/MacOS/PodFlow";
    BOOL allowed = NO;
    for (NSString *dir in @[@"Applications", @"Library/Application Support/PodFlow/staging"]) {
        NSString *folder = [NSHomeDirectory() stringByAppendingPathComponent:dir];
        if ([[folder stringByAppendingPathComponent:suffix] isEqualToString:@(path)]) allowed = YES;
    }
    if (!allowed) return NO;
    SecCodeRef code = NULL;
    SecRequirementRef requirement = NULL;
    NSDictionary *attrs = @{(__bridge id)kSecGuestAttributePid: @(parent)};
    BOOL valid = SecCodeCopyGuestWithAttributes(NULL, (__bridge CFDictionaryRef)attrs,
                     kSecCSDefaultFlags, &code) == errSecSuccess &&
        SecRequirementCreateWithString(CFSTR("identifier \"io.github.euvinicios.PodFlow\""),
                     kSecCSDefaultFlags, &requirement) == errSecSuccess &&
        SecCodeCheckValidity(code, kSecCSDefaultFlags, requirement) == errSecSuccess;
    if (code) CFRelease(code);
    if (requirement) CFRelease(requirement);
    return valid && parent == getppid();
}

int main(void) {
    @autoreleasepool {
        if (!allowedParent()) return 1;
        SecKeychainSetUserInteractionAllowed(false);
        NSData *input = NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
        NSArray *args = [NSJSONSerialization JSONObjectWithData:input options:0 error:nil];
        if (![args isKindOfClass:NSArray.class] || (args.count != 2 && args.count != 3)) return 2;
        NSDictionary *query = @{
            (id)kSecClass: (id)kSecClassGenericPassword,
            (id)kSecAttrService: [@"PodFlow macOS / " stringByAppendingString:args[0]],
            (id)kSecAttrAccount: args[1]
        };
        NSMutableDictionary *item = query.mutableCopy;
        OSStatus status;
        if (args.count == 2) {
            CFTypeRef data = NULL;
            item[(id)kSecReturnData] = @YES;
            status = SecItemCopyMatching((__bridge CFDictionaryRef)item, &data);
            if (status == errSecSuccess)
                [NSFileHandle.fileHandleWithStandardOutput writeData:CFBridgingRelease(data)];
        } else if (args[2] == NSNull.null) {
            status = SecItemDelete((__bridge CFDictionaryRef)query);
        } else {
            NSDictionary *update = @{(id)kSecValueData: [args[2] dataUsingEncoding:NSUTF8StringEncoding]};
            [item addEntriesFromDictionary:update];
            status = SecItemAdd((__bridge CFDictionaryRef)item, NULL);
            if (status == errSecDuplicateItem)
                status = SecItemUpdate((__bridge CFDictionaryRef)query, (__bridge CFDictionaryRef)update);
        }
        if (status == errSecItemNotFound) return 3;
        if (status != errSecSuccess) fprintf(stderr, "Keychain (%d)\n", (int)status);
        return status != errSecSuccess;
    }
}
