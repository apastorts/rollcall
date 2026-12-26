#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN
/// Runs the Python scanner inside the app. Call `begin` once on the main thread, the rest from any other thread.
@interface Scanner : NSObject
+ (nullable NSString *)begin;                         // an error message, or nil
+ (nullable NSString *)startDemo:(BOOL)demo;          // the address to show
+ (nullable NSString *)ensure;                        // an address to load again, or an empty string
+ (nullable NSString *)saveCsv;                       // the path of the file to share
@end
NS_ASSUME_NONNULL_END
