"""Checks of the model's Slovak text."""

import pytest

from texts import count, text_problems, tidy


@pytest.mark.parametrize("text", ["Cena je 120 €.", "Spolu 1 200,50 EUR", "Tešíme sa na spoluprácu.", "Dobrý deň, dakujeme za dopyt.",
                                  "Kvalita je kľúčová.", "Vieme, že rastiete.", "Dopravu zabezpečíme.", "Dodacia lehota je krátka.",
                                  "Objednávku do týždňa posúdime.", "Dodáme podľa aktuálnej kapacity."])
def test_problem_is_found(text):
    assert text_problems(text)


@pytest.mark.parametrize("text", ["Ďakujeme za dopyt na 60 rámov.", "Konzola 40×40 mm, trieda EXC2 podľa EN 1090-2.",
                                  "Je vhodná na dopravníky.", "Prosíme o výkres, potvrďte rozmery.", "Pre vás a vašu stavbu."])
def test_normal_text_passes(text):
    assert text_problems(text) == []


def test_email_may_state_the_lead_time():
    assert text_problems("Dodacia lehota je 3 týždne.", terms=False) == []


def test_tidy_unifies_the_polite_form():
    assert tidy("Ponúkame Vám rám pre Vašu halu. Vám aj Váš technik.") == "Ponúkame vám rám pre vašu halu. Vám aj váš technik."


def test_tidy_corrects_what_the_model_repeats():
    assert tidy("dakujeme za dopyt") == "ďakujeme za dopyt" and tidy("Dakujeme.") == "Ďakujeme."
    assert tidy("Ponuka MV-1 – rámy 80–160 mm") == "Ponuka MV-1, rámy 80–160 mm"


def test_count():
    assert [count(n, "dodávka") for n in (1, 2, 5)] == ["1 dodávka", "2 dodávky", "5 dodávok"]
    assert count(2500, "ks") == "2 500 ks" and count(1.5, "kg") == "1,5 kg"
