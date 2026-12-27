import re


def terms(query):
    result = {}
    for word in re.findall(r"[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+", query.lower()):
        if len(word) < 2:
            continue
        han = "\u3400" <= word[0] <= "\u9fff"
        if not han or len(word) <= 4:
            result[word] = None
        if han:
            for n in range(2, 5):
                for i in range(len(word) - n + 1):
                    result[word[i : i + n]] = None
    return list(result)
