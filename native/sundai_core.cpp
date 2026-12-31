#include "sundai_core.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace {

using Frequency = std::unordered_map<std::string, int>;

struct Codepoint {
    std::uint32_t value;
    std::string bytes;
};

std::vector<Codepoint> decode_utf8(const char* input) {
    std::vector<Codepoint> result;
    if (!input) return result;

    const unsigned char* p =
        reinterpret_cast<const unsigned char*>(input);

    while (*p) {
        std::uint32_t cp = 0;
        int length = 0;

        if (*p < 0x80) {
            cp = *p;
            length = 1;
        } else if ((*p & 0xE0) == 0xC0) {
            cp = *p & 0x1F;
            length = 2;
        } else if ((*p & 0xF0) == 0xE0) {
            cp = *p & 0x0F;
            length = 3;
        } else if ((*p & 0xF8) == 0xF0) {
            cp = *p & 0x07;
            length = 4;
        } else {
            ++p;
            continue;
        }

        bool valid = true;

        for (int i = 1; i < length; ++i) {
            if (p[i] == 0 || (p[i] & 0xC0) != 0x80) {
                valid = false;
                break;
            }

            cp = (cp << 6) | (p[i] & 0x3F);
        }

        if (!valid) {
            ++p;
            continue;
        }

        if ((length == 2 && cp < 0x80) ||
            (length == 3 && cp < 0x800) ||
            (length == 4 && cp < 0x10000) ||
            cp > 0x10FFFF ||
            (cp >= 0xD800 && cp <= 0xDFFF)) {
            ++p;
            continue;
        }

        Codepoint item;
        item.value = cp;
        item.bytes.assign(
            reinterpret_cast<const char*>(p),
            static_cast<std::size_t>(length)
        );

        result.push_back(std::move(item));
        p += length;
    }

    return result;
}

bool is_letter_or_number(std::uint32_t cp) {
    if ((cp >= 'a' && cp <= 'z') ||
        (cp >= 'A' && cp <= 'Z') ||
        (cp >= '0' && cp <= '9')) {
        return true;
    }

    // Latin, Greek, Cyrillic, Hebrew, Arabic,
    // Indic, Thai, CJK, Hangul, dan alfabet lain.
    return
        (cp >= 0x00C0 && cp <= 0x02FF) ||
        (cp >= 0x0370 && cp <= 0x052F) ||
        (cp >= 0x0531 && cp <= 0x1FFF) ||
        (cp >= 0x2C00 && cp <= 0xD7FF) ||
        (cp >= 0xF900 && cp <= 0xFDCF) ||
        (cp >= 0xFDF0 && cp <= 0xFFEF) ||
        (cp >= 0x10000 && cp <= 0x1EFFF);
}

bool is_combining_mark(std::uint32_t cp) {
    return
        (cp >= 0x0300 && cp <= 0x036F) ||
        (cp >= 0x1AB0 && cp <= 0x1AFF) ||
        (cp >= 0x1DC0 && cp <= 0x1DFF) ||
        (cp >= 0x20D0 && cp <= 0x20FF) ||
        (cp >= 0xFE20 && cp <= 0xFE2F);
}

std::uint32_t lowercase_codepoint(std::uint32_t cp) {
    if (cp >= 'A' && cp <= 'Z') {
        return cp + 32;
    }

    // Latin-1 uppercase.
    if ((cp >= 0x00C0 && cp <= 0x00D6) ||
        (cp >= 0x00D8 && cp <= 0x00DE)) {
        return cp + 32;
    }

    // Greek uppercase.
    if (cp >= 0x0391 && cp <= 0x03AB && cp != 0x03A2) {
        return cp + 32;
    }

    // Cyrillic uppercase.
    if (cp >= 0x0410 && cp <= 0x042F) {
        return cp + 32;
    }

    return cp;
}

std::string encode_utf8(std::uint32_t cp) {
    std::string out;

    if (cp <= 0x7F) {
        out.push_back(static_cast<char>(cp));
    } else if (cp <= 0x7FF) {
        out.push_back(static_cast<char>(0xC0 | (cp >> 6)));
        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else if (cp <= 0xFFFF) {
        out.push_back(static_cast<char>(0xE0 | (cp >> 12)));
        out.push_back(static_cast<char>(
            0x80 | ((cp >> 6) & 0x3F)
        ));
        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else {
        out.push_back(static_cast<char>(0xF0 | (cp >> 18)));
        out.push_back(static_cast<char>(
            0x80 | ((cp >> 12) & 0x3F)
        ));
        out.push_back(static_cast<char>(
            0x80 | ((cp >> 6) & 0x3F)
        ));
        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    }

    return out;
}

std::vector<std::string> tokenize(const char* input) {
    std::vector<std::string> tokens;
    std::string current;

    for (const auto& item : decode_utf8(input)) {
        const auto cp = item.value;

        if (is_letter_or_number(cp)) {
            current += encode_utf8(lowercase_codepoint(cp));
        } else if (is_combining_mark(cp) && !current.empty()) {
            current += item.bytes;
        } else if (!current.empty()) {
            tokens.push_back(std::move(current));
            current.clear();
        }
    }

    if (!current.empty()) {
        tokens.push_back(std::move(current));
    }

    return tokens;
}

Frequency frequencies(const std::vector<std::string>& tokens) {
    Frequency result;

    for (const auto& token : tokens) {
        ++result[token];
    }

    return result;
}

} // namespace

extern "C" int sundai_rank(
    const char* query,
    const char* const* documents,
    int count,
    double* scores
) {
    if (!query || !documents || !scores || count < 0) {
        return -1;
    }

    if (count == 0) return 0;

    const auto query_tokens = tokenize(query);

    if (query_tokens.empty()) {
        for (int i = 0; i < count; ++i) {
            scores[i] = 0.0;
        }
        return 0;
    }

    std::vector<Frequency> document_terms;
    std::vector<int> document_lengths;
    document_terms.reserve(count);
    document_lengths.reserve(count);

    std::unordered_map<std::string, int> document_frequency;
    double total_length = 0.0;

    for (int i = 0; i < count; ++i) {
        auto tokens = tokenize(documents[i]);
        auto freq = frequencies(tokens);

        for (const auto& term : freq) {
            ++document_frequency[term.first];
        }

        document_lengths.push_back(
            static_cast<int>(tokens.size())
        );

        total_length += tokens.size();
        document_terms.push_back(std::move(freq));
    }

    const double average_length =
        total_length / static_cast<double>(count);

    constexpr double k1 = 1.2;
    constexpr double b = 0.75;

    const std::unordered_set<std::string> unique_query_terms(
        query_tokens.begin(), query_tokens.end()
    );

    for (int i = 0; i < count; ++i) {
        double score = 0.0;
        const double length = document_lengths[i];

        for (const auto& term : unique_query_terms) {
            auto tf_it = document_terms[i].find(term);

            if (tf_it == document_terms[i].end()) continue;

            const double tf = tf_it->second;
            const double df = document_frequency[term];
            const double n = static_cast<double>(count);

            const double idf = std::log(
                1.0 + (n - df + 0.5) / (df + 0.5)
            );

            const double denominator =
                tf + k1 * (
                    1.0 - b +
                    b * length / std::max(average_length, 1.0)
                );

            score += idf *
                (tf * (k1 + 1.0)) / denominator;
        }

        scores[i] = score;
    }

    return 0;
}

extern "C" const char* sundai_version() {
    return "SundAi Native Retrieval 0.2.0";
}
