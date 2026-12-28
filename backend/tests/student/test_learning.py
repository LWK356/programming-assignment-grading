"""验证“改对、能解释、会迁移”三种不同证据。仅使用虚构学生和临时数据库。"""

from backend.student.catalog import ITEMS

PROGRESS = "/assignments/A3/progress"
CONFLICT = ITEMS["I1"].starter.replace("> 60", "% 100 >= 60")
VARIANT = ITEMS["V1"].starter.replace("> 99", ">= 99")


def predict(info, pick):
    return {
        "kind": "predict",
        "round_rev": info["rev"],
        "challenge_id": info["challenge"]["challenge_id"],
        "pick": pick,
    }


def test_first_success_unknown_then_locate_and_retry(student, correct):
    assert student.get(PROGRESS)["items"][0]["fix"] == "not_started"
    submitted = student.submit(correct)
    path = "/learning-rounds/" + submitted["round_id"]
    info = student.get(path)
    assert info["old_submission_id"] is None and info["starter_rev"] == "starter-v1"
    assert info["new_submission_id"] == submitted["submission_id"]
    assert set(info["challenge"]) == {"challenge_id", "kind", "input", "options"}
    assert info["progress"]["predict_example"] == "not_started"
    post = path + "/attempts"
    student.post(post, predict(info, 5000), expect=422)
    assert (
        student.post(post, {"kind": "example", "round_rev": 1, "input": [60]}, expect=409)["code"]
        == "PREDICTION_REQUIRED"
    )
    request = predict(info, None)
    unsure = student.post(post, request, key="one-prediction")
    assert unsure["attempt"]["verdict"] == "unsure"
    assert unsure["next_challenge"]["kind"] == "locate"
    assert student.post(post, request, key="one-prediction") == unsure
    assert student.post(post, request, expect=409)["code"] == "ROUND_STALE"
    assert student.post(post, {**request, "round_rev": 2}, expect=409)["code"] == "CHALLENGE_USED"
    locate = unsure["next_challenge"]

    def select(c, rev, positions):
        return {
            "kind": "locate",
            "round_rev": rev,
            "challenge_id": c["challenge_id"],
            "positions": positions,
        }

    student.post(post, select(locate, 2, ["n", "n"]), expect=422)
    wrong = student.post(post, select(locate, 2, ["n"]))
    assert wrong["attempt"]["verdict"] == "wrong"
    retry = wrong["next_challenge"]
    assert retry["challenge_id"] != locate["challenge_id"]
    changed = [str(i) for i, v in enumerate(retry["input"]) if v == 60]
    right = student.post(post, select(retry, 3, changed))
    assert (
        right["attempt"]["verdict"] == "pass"
        and right["progress"]["predict_example"] == "attempted"
    )
    assert right["next_challenge"]["input"] != locate["input"]
    peek = student.post(
        post,
        {"kind": "peek", "round_rev": 4, "challenge_id": right["next_challenge"]["challenge_id"]},
    )
    assert peek["attempt"]["verdict"] == "viewed"
    assert peek["next_challenge"]["input"] not in [
        locate["input"],
        right["next_challenge"]["input"],
    ]
    assert [a["seq"] for a in student.get(path)["attempts"]] == [1, 2, 3, 4]


def test_learning_evidence_versions_and_variants(student, correct):
    student.submit()
    before = student.submit(CONFLICT)
    new = student.submit(correct)
    rid = new["round_id"]
    path = "/learning-rounds/" + rid
    state = student.get(path)
    assert state["old_submission_id"] == before["submission_id"]
    assert state["new_submission_id"] == new["submission_id"]
    assert state["old_suite_id"] == state["new_suite_id"] == "T1"
    challenge = state["challenge"]
    assert "expected" not in challenge and "old_actual" not in challenge
    pick = ITEMS["I1"].reference(challenge["input"])
    receipt = student.post(path + "/attempts", predict(state, pick))
    assert receipt["attempt"]["verdict"] == "pass"
    assert receipt["attempt"]["old_actual"] != receipt["attempt"]["observed"]["actual"]
    assert receipt["next_challenge"] is None and receipt["round_rev"] == 2

    def example(rev, values, expect=201):
        return student.post(
            path + "/attempts",
            {"round_rev": rev, "kind": "example", "input": values},
            expect=expect,
        )

    for values in ([101], [True], [], [0] * 9):
        assert example(2, values, 422)["field"] == "input"
    assert example(2, [59, 60, 85])["attempt"]["verdict"] == "copied"
    assert example(3, [60])["attempt"]["verdict"] == "same"
    yes = example(4, [100])
    assert yes["attempt"]["old_actual"] == 0 and yes["attempt"]["observed"]["actual"] == 1
    assert yes["progress"]["predict_example"] == "passed"
    assert example(5, [85])["progress"]["predict_example"] == "passed"
    text = path + "/explanations"
    student.post(text, {"round_rev": 6, "text": "  "}, expect=422)
    explanation = {"round_rev": 6, "text": "我比较了两个版本。"}
    first = student.post(text, explanation, key="test-text")
    assert first["state"] == "pending" and first["review_rev"] == 0
    assert student.post(text, explanation, key="test-text") == first
    with student.database() as db:
        db.execute(
            "UPDATE explanations SET state='confirmed',review_rev=1 WHERE explanation_id=?",
            (first["explanation_id"],),
        )
    second = student.post(text, {"round_rev": 7, "text": "以前只比较余数，改后比较原始分数。"})
    assert (second["rev"], second["state"]) == (2, "pending")
    info = student.get(path)
    assert [e["state"] for e in info["explanations"]] == ["confirmed", "pending"]
    assert not info["progress"]["recalled"]
    student.post(
        path + "/attempts", {"kind": "recall", "round_rev": 8, "source_round_id": "R0"}, expect=422
    )
    recall = student.post(
        path + "/attempts", {"kind": "recall", "round_rev": 8, "source_round_id": rid}
    )
    assert recall["progress"]["recalled"] and recall["attempt"]["recalled_text"] == second["text"]
    for wrong in ({}, {"parent_round_id": "Rother"}):
        assert student.submit(VARIANT, item="V1", expect=409, **wrong)["code"] == "ROUND_STALE"
    student.submit(item="V1", parent_round_id=rid)
    assert student.get(path)["progress"]["variant"] == "attempted"
    variant = student.submit(VARIANT, item="V1", parent_round_id=rid)
    assert variant["round_id"] == rid
    final = student.get(path)
    assert final["progress"]["variant"] == "passed"
    assert final["progress"]["explanation_state"] == "pending"
    assert final["variant_submission_id"] == variant["submission_id"]
    assert student.get(PROGRESS)["items"] == [final["progress"]]
    assert student.get("/items/I1/submissions")["items"][0]["attempt_no"] == 3
    assert student.get("/items/V1/submissions")["items"][0]["attempt_no"] == 2
    assert student.get("/submissions/" + variant["submission_id"])["source"] == VARIANT


def test_replacement_archives_without_copying_results(student, correct):
    student.submit(item="V1", expect=404, parent_round_id="unknown")
    passed = student.submit(correct)
    key = passed["round_id"]
    path = "/learning-rounds/" + key
    previous = student.get(path)
    variant = student.submit(VARIANT, item="V1", parent_round_id=key)
    student.submit()
    old = student.get(path)
    assert old["archived"] and old["challenge"] is None and old["progress"]["variant"] == "passed"
    assert student.get("/submissions/" + variant["submission_id"])["round_id"] == key
    assert (
        student.get("/items/V1/submissions")["items"][0]["submission_id"]
        == variant["submission_id"]
    )
    assert student.get(PROGRESS)["items"][0]["fix"] == "attempted"
    assert len(student.get("/assignments/A3")["items"]) == 1
    assert (
        student.post(path + "/attempts", predict(previous, None), expect=409)["code"]
        == "ROUND_STALE"
    )
    assert (
        student.post(path + "/explanations", {"round_rev": 2, "text": "旧页误操作"}, expect=409)[
            "code"
        ]
        == "ROUND_STALE"
    )
    fresh = student.submit(correct)
    assert fresh["round_id"] != key
    assert student.get(PROGRESS)["items"][0]["variant"] == "not_started"
    assert (
        student.submit(VARIANT, item="V1", parent_round_id=key, expect=409)["code"] == "ROUND_STALE"
    )


def test_additional_originals_and_variants(student):
    assert [r["code"] for r in student.get("/assignments/A4")["items"]] == ["Q02", "Q03"]
    for item, variant, wrong, right in [("I2", "V2", "+= 1", "+= x"), ("I3", "V3", "!= 0", "== 0")]:
        code = ITEMS[item].starter.replace(wrong, right)
        result = student.submit(code, item=item)
        path = "/learning-rounds/" + result["round_id"]
        current = student.get(path)
        assert current["challenge"] and current["variant_item_id"] == variant
        target = ITEMS[item].reference(current["challenge"]["input"])
        assert (
            student.post(path + "/attempts", predict(current, target))["attempt"]["verdict"]
            == "pass"
        )
        student.submit(
            ITEMS[variant].starter.replace(wrong, right),
            item=variant,
            parent_round_id=result["round_id"],
        )
        assert student.get(path)["progress"]["variant"] == "passed"
    assert len(student.get("/assignments/A4")["items"]) == 4
