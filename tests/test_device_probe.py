from scripts.device_probe import parse_cpu_features, parse_meminfo


def test_only_features_shared_by_every_core_count():
    # A phone with one newer core cluster must not be treated as if all cores had dot product.
    cpuinfo = (
        "processor\t: 0\nFeatures\t: fp asimd aes crc32\n\n"
        "processor\t: 7\nFeatures\t: fp asimd aes crc32 asimdhp asimddp\n"
    )
    assert parse_cpu_features(cpuinfo) == []
    both = cpuinfo.replace("fp asimd aes crc32\n", "fp asimd aes crc32 asimddp\n")
    assert parse_cpu_features(both) == ["dotprod"]


def test_i8mm_is_not_confused_with_svei8mm():
    assert parse_cpu_features("Features\t: svei8mm asimddp\n") == ["dotprod"]


def test_cpu_without_feature_lines():
    assert parse_cpu_features("processor : 0\nflags : sse4_2 avx2\n") == []


def test_meminfo_in_megabytes():
    text = "MemTotal:        3884404 kB\nMemFree:          100000 kB\nMemAvailable:    1536000 kB\n"
    assert parse_meminfo(text) == {"total_mb": 3793, "available_mb": 1500, "swap_mb": 0}
