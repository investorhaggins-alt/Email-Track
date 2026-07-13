from app.services.spam_lint import lint_message


def test_clean_message_has_no_issues():
    issues = lint_message("Quick question for Acme", "Hi Jane, noticed your recent launch. Worth a chat?")
    assert issues == []


def test_spam_trigger_phrase_detected():
    issues = lint_message("100% free trial today", "Act now and claim your free gift!")
    assert any("spam trigger" in issue for issue in issues)


def test_excessive_caps_detected():
    issues = lint_message("BUY NOW AND SAVE BIG", "normal body")
    assert any("uppercase" in issue for issue in issues)


def test_excessive_exclamation_detected():
    issues = lint_message("Amazing offer!!!", "normal body")
    assert any("exclamation" in issue for issue in issues)


def test_deceptive_reply_prefix_on_initial_email():
    issues = lint_message("Re: our conversation", "normal body", is_followup=False)
    assert any("deceptive" in issue for issue in issues)


def test_reply_prefix_allowed_on_followup():
    issues = lint_message("Re: quick idea for Acme", "Following up on my last note.", is_followup=True)
    assert not any("deceptive" in issue for issue in issues)
