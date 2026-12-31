#ifndef SUNDAI_CORE_HPP
#define SUNDAI_CORE_HPP

#if defined(__GNUC__) || defined(__clang__)
#define SUNDAI_API __attribute__((visibility("default")))
#else
#define SUNDAI_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

SUNDAI_API int sundai_rank(
    const char* query,
    const char* const* documents,
    int count,
    double* scores
);

SUNDAI_API const char* sundai_version();

#ifdef __cplusplus
}
#endif

#endif
