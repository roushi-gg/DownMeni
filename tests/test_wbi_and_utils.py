"""Unit tests for WBI signing, URL parsing, filename sanitization, and CDN ranking."""

from downmeni.api.wbi import extract_wbi_key, get_mixin_key, sign_wbi_params
from downmeni.core.cdn import CDNSelector, classify_cdn_host
from downmeni.utils import format_bytes, format_duration, parse_bilibili_input, sanitize_filename


def test_wbi_signing_deterministic():
    img_key = extract_wbi_key("https://i0.hdslb.com/bfs/wbi/7cd084941338484aae1ad9425b84077c.png")
    sub_key = extract_wbi_key("https://i0.hdslb.com/bfs/wbi/4932caff0ff746eab6f01bf08b70ac45.png")
    assert img_key == "7cd084941338484aae1ad9425b84077c"
    assert sub_key == "4932caff0ff746eab6f01bf08b70ac45"

    mixin = get_mixin_key(img_key + sub_key)
    assert len(mixin) == 32
    assert mixin == "ea1db124af3c7062474693fa704f4ff8"

    signed = sign_wbi_params({"foo": "114", "bar": "514", "baz": "1919810"}, img_key, sub_key, wts=1702204169)
    assert signed["wts"] == "1702204169"
    assert len(signed["w_rid"]) == 32
    # Deterministic MD5
    signed2 = sign_wbi_params({"baz": "1919810", "foo": "114", "bar": "514"}, img_key, sub_key, wts=1702204169)
    assert signed["w_rid"] == signed2["w_rid"]


def test_parse_bilibili_inputs():
    assert parse_bilibili_input("BV1xx411c7mD").value == "BV1xx411c7mD"
    assert parse_bilibili_input("https://www.bilibili.com/video/BV1GJ411x7h7/?p=2").value == "BV1GJ411x7h7"
    p_av = parse_bilibili_input("https://www.bilibili.com/video/av170001")
    assert p_av.kind == "aid" and p_av.value == "170001"
    p_ep = parse_bilibili_input("https://www.bilibili.com/bangumi/play/ep12345")
    assert p_ep.kind == "ep" and p_ep.value == "12345"
    p_ss = parse_bilibili_input("ss67890")
    assert p_ss.kind == "ss" and p_ss.value == "67890"
    p_b23 = parse_bilibili_input("看这个视频 https://b23.tv/AbCdEf1 很赞")
    assert p_b23.kind == "b23" and p_b23.value == "https://b23.tv/AbCdEf1"
    assert parse_bilibili_input("not a video") is None


def test_cdn_ranking_avoids_pcdn_and_demotes_failures():
    urls = [
        "https://xy123x45x67x89xy.mcdn.bilivideo.cn:4483/v1/resource/test.m4s",
        "https://upos-sz-mirrorhw.bilivideo.com/upgcxcode/test.m4s",
        "https://upos-sz-mirrorcos.bilivideo.com/upgcxcode/test.m4s",
        "https://114.114.114.114/test.m4s",
    ]
    selector = CDNSelector(prefer_official=True, avoid_pcdn=True)
    ranked = selector.rank_urls(urls)
    assert "mirrorcos" in ranked[0]
    assert "mirrorhw" in ranked[1]
    assert "mcdn" in ranked[2]
    assert "114.114.114.114" in ranked[3]

    # Demote mirrorcos after failure
    selector.record_failure(ranked[0])
    ranked2 = selector.rank_urls(urls)
    assert "mirrorhw" in ranked2[0]
    assert classify_cdn_host(ranked2[0])[0] == "UPOS-HW"


def test_formatting_and_sanitize():
    assert sanitize_filename('a/b:c*d?"e<f>g|h') == "a_b_c_d_e_f_g_h"
    assert format_bytes(1024 * 1024) == "1.00 MB"
    assert format_duration(3665) == "01:01:05"
