#ifndef UTIL_H
#define UTIL_H

#include <stdint.h>

/* unix epoch ms (CLOCK_REALTIME, NTP 동기화된 시계) */
int64_t now_ms(void);
/* 경과 시간 측정용 단조 시계 (us) */
int64_t mono_us(void);
void sleep_ms(int ms);

extern int g_verbose;

void log_msg(char level, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
#define LOGE(...) log_msg('E', __VA_ARGS__)
#define LOGW(...) log_msg('W', __VA_ARGS__)
#define LOGI(...) log_msg('I', __VA_ARGS__)
#define LOGD(...) do { if (g_verbose) log_msg('D', __VA_ARGS__); } while (0)

#endif
