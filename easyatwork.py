
# ------------------------------------------------
import os
import sys

try:
    import setuptools
except ImportError:
    pass

import time
import json
import urllib.parse
from datetime import datetime, timedelta
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from dotenv import load_dotenv

# Charge les variables du fichier .env
load_dotenv()

# --- CONFIGURATION SÉCURISÉE ---
EASY_URL = "https://app.easyatwork.com/login"
EASY_LIST_URL = "https://app.easyatwork.com/scheduling/my/list"
EVENT_TITLE = "Travail McDonald's"
EVENT_LOCATION = "McDonald's Cheseaux"

# Récupération de l'adresse mail et du mot de passe (mail de la personne à qui on partage) depuis le fichier .env
EASY_USER = os.getenv("EASY_USER")
EASY_PASS = os.getenv("EASY_PASS")
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL")

# Vérification de sécurité pour ne pas lancer le script si le .env est mal fait
if not EASY_USER or not EASY_PASS:
    print("❌ ERREUR : Identifiants introuvables.")
    print("👉 Il faut un fichier '.env' avec EASY_USER et EASY_PASS dedans.")
    sys.exit()

# Fichier historique des horaires
HISTORY_FILE = "historique_shifts.json"


def save_history(history_set):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(list(history_set), f, ensure_ascii=False, indent=2)


def load_and_clean_history():
    if not os.path.exists(HISTORY_FILE):
        return set()

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            history_set = set(data)
    except Exception:
        return set()

    now_str = datetime.now().strftime("%Y%m%dT%H%M%S")
    cleaned_set = set()
    modified = False

    for uid in history_set:
        try:
            parts = uid.split("_")
            end_iso = parts[1]
            if end_iso > now_str:
                cleaned_set.add(uid)
            else:
                modified = True
        except Exception:
            modified = True

    if modified:
        save_history(cleaned_set)
        print("🧹 Historique nettoyé : dates passées supprimées.")

    return cleaned_set


def parse_shift_datetime(date_text, time_text):
    months = {
        "janv.": 1, "févr.": 2, "mars": 3, "avr.": 4,
        "mai": 5, "juin": 6, "juil.": 7, "août": 8,
        "sept.": 9, "oct.": 10, "nov.": 11, "déc.": 12,
        "janvier": 1, "février": 2, "fevrier": 2, "avril": 4,
        "juillet": 7, "aout": 8, "septembre": 9,
        "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12
    }

    try:
        parts = date_text.strip().split()
        day = int(parts[0])
        month = months.get(parts[1].lower())
        year = int(parts[2])
        if not month:
            return None

        hour_str, minute_str = time_text.strip().split(":")
        return datetime(year, month, day, int(hour_str), int(minute_str))
    except Exception:
        return None


def get_stealth_driver():
    print("🚀 Lancement du navigateur...")
    current_folder = os.path.dirname(os.path.abspath(__file__))
    profile_path = os.path.join(current_folder, "chrome_profile")

    if not os.path.exists(profile_path):
        os.makedirs(profile_path)

    options = uc.ChromeOptions()
    driver = uc.Chrome(
        options=options,
        user_data_dir=profile_path,
        use_subprocess=True,
        # version_main=152  # A supprimer ou adapter si erreur
    )
    driver.maximize_window()
    return driver


def scrape_shifts(driver):
    shifts = []
    now = datetime.now()
    print(f"--- 1. Connexion ({EASY_USER}) ---")
    driver.get(EASY_URL)
    time.sleep(3)

    try:
        popup_btns = driver.find_elements(By.XPATH, "//button[contains(., 'Ok')]")
        if popup_btns:
            popup_btns[0].click()
            time.sleep(1)
    except Exception:
        pass

    try:
        email_inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='email']")
        if len(email_inputs) == 0:
            print("Déjà connecté (Session active) !")
        else:
            print("Remplissage des identifiants...")
            email_field = email_inputs[0]
            driver.execute_script("arguments[0].value = arguments[1];", email_field, EASY_USER)
            driver.execute_script("arguments[0].dispatchEvent(new Event('input'));", email_field)

            pass_field = driver.find_element(By.CSS_SELECTOR, "input[type='password']")
            driver.execute_script("arguments[0].value = arguments[1];", pass_field, EASY_PASS)
            driver.execute_script("arguments[0].dispatchEvent(new Event('input'));", pass_field)

            time.sleep(0.5)
            pass_field.send_keys(Keys.RETURN)
            time.sleep(6)
    except Exception as e:
        print(f"Info Login: {e}")

    print("Navigation vers le planning...")
    driver.get(EASY_LIST_URL)
    try:
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.TAG_NAME, "tr")))
        time.sleep(3)
        rows = driver.find_elements(By.TAG_NAME, "tr")
        print(f"Lignes trouvées : {len(rows)}")

        for row in rows:
            cells = row.find_elements(By.TAG_NAME, "td")
            if len(cells) >= 7:
                date_txt = cells[4].get_attribute("textContent").strip()
                start_txt = cells[5].get_attribute("textContent").strip()
                end_txt = cells[6].get_attribute("textContent").strip()

                if "202" in date_txt and ":" in start_txt and ":" in end_txt:
                    start_dt = parse_shift_datetime(date_txt, start_txt)
                    end_dt = parse_shift_datetime(date_txt, end_txt)

                    if start_dt and end_dt:
                        # Gestion des horaires qui finissent après minuit
                        if end_dt <= start_dt:
                            end_dt += timedelta(days=1)

                        # On ignore les horaires déjà passés
                        if end_dt <= now:
                            continue

                        shifts.append({
                            "title": EVENT_TITLE,
                            "start": start_dt.strftime("%Y%m%dT%H%M%S"),
                            "end": end_dt.strftime("%Y%m%dT%H%M%S"),
                            "start_dt": start_dt,
                            "end_dt": end_dt,
                            "raw": f"{date_txt} ({start_txt} - {end_txt})"
                        })
                        print(f"✅ Trouvé : {date_txt} ({start_txt} - {end_txt})")
    except Exception as e:
        print(f"Erreur lecture tableau : {e}")

    return shifts


def build_time_variants(dt):
    """Génère les formats d'heure possibles dans Google Agenda (FR 24h et EN 12h)."""
    h24 = dt.hour
    m = dt.minute
    variants = {
        f"{h24:02d}:{m:02d}",
        f"{h24}:{m:02d}",
        f"{h24:02d}h{m:02d}",
        f"{h24}h{m:02d}",
    }
    if m == 0:
        variants.add(f"{h24:02d}h")
        variants.add(f"{h24}h")

    # Format 12h au cas où Google Agenda est en anglais
    suffix = "am" if h24 < 12 else "pm"
    h12 = h24 % 12 or 12
    variants.add(f"{h12}:{m:02d}{suffix}")
    variants.add(f"{h12}:{m:02d} {suffix}")
    if m == 0:
        variants.add(f"{h12}{suffix}")
        variants.add(f"{h12} {suffix}")

    return variants


def is_shift_in_google_calendar(driver, shift):
    """Ouvre la vue jour de Google Agenda et vérifie si l'événement est réellement présent."""
    dt = shift["start_dt"]
    day_url = f"https://calendar.google.com/calendar/r/day/{dt.year}/{dt.month}/{dt.day}"
    driver.get(day_url)

    try:
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "[role='main']"))
        )
        # Laisse le temps aux événements de la journée de s'afficher
        time.sleep(2.5)

        title_lower = shift["title"].lower()
        time_variants = build_time_variants(dt)

        # Récupère les blocs d'événements affichés dans la grille du jour
        elements = driver.find_elements(
            By.CSS_SELECTOR,
            "[role='main'] [data-eventchip], [role='main'] [role='button']"
        )

        for el in elements:
            text_content = (el.get_attribute("textContent") or "").lower()
            aria_label = (el.get_attribute("aria-label") or "").lower()
            combined = f"{text_content} {aria_label}"

            if title_lower in combined:
                if any(t in combined for t in time_variants):
                    return True

        return False
    except Exception as e:
        print(f"⚠️ Erreur lors de la vérification de l'agenda pour {shift['raw']} : {e}")
        return False


def create_shift_in_google_calendar(driver, shift):
    """Crée l'événement via le formulaire Google Agenda et clique explicitement sur Enregistrer."""
    dates = f"{shift['start']}/{shift['end']}"
    text = urllib.parse.quote(shift["title"])
    location = urllib.parse.quote(EVENT_LOCATION)

    base_link = (
        f"https://calendar.google.com/calendar/render"
        f"?action=TEMPLATE&text={text}&dates={dates}&location={location}"
    )

    if CONTACT_EMAIL and "@" in CONTACT_EMAIL:
        base_link += f"&add={urllib.parse.quote(CONTACT_EMAIL)}"

    driver.get(base_link)

    WebDriverWait(driver, 15).until(EC.title_contains("Google"))
    time.sleep(2.5)

    # 1. Clic explicite sur le bouton Enregistrer / Save (plus fiable que Ctrl+S seul)
    saved = False
    save_xpaths = [
        "//button[.//span[normalize-space()='Enregistrer' or normalize-space()='Save']]",
        "//button[@aria-label='Enregistrer' or @aria-label='Save']",
        "//div[@role='button'][.//span[normalize-space()='Enregistrer' or normalize-space()='Save']]",
    ]

    for xpath in save_xpaths:
        btns = driver.find_elements(By.XPATH, xpath)
        if btns:
            try:
                btns[0].click()
                saved = True
                break
            except Exception:
                pass

    # Secours si le bouton n'a pas été trouvé
    if not saved:
        ActionChains(driver).key_down(Keys.CONTROL).send_keys("s").key_up(Keys.CONTROL).perform()

    time.sleep(1.5)

    # 2. Validation de la pop-up d'invitation si CONTACT_EMAIL est renseigné
    try:
        send_btns = driver.find_elements(
            By.XPATH,
            "//button[.//span[normalize-space()='Envoyer' or normalize-space()='Send']] "
            "| //span[normalize-space()='Envoyer' or normalize-space()='Send']"
        )
        if send_btns:
            send_btns[-1].click()
            time.sleep(1.5)
    except Exception:
        pass

    # Attendre que Google Agenda quitte la page d'édition
    try:
        WebDriverWait(driver, 8).until(lambda d: "eventedit" not in d.current_url)
    except Exception:
        time.sleep(2)


def sync_with_google_calendar(driver, shifts):
    history = load_and_clean_history()

    print("\n--- 2. Connexion et vérification dans Google Agenda ---")
    driver.get("https://calendar.google.com/")
    time.sleep(3)

    if "signin" in driver.current_url or "ServiceLogin" in driver.current_url or "accounts.google.com" in driver.current_url:
        print("\n⚠️  CONNEXION REQUISE À GOOGLE (connecte-toi dans la fenêtre Chrome)")
        while "calendar.google.com" not in driver.current_url:
            time.sleep(2)
        time.sleep(3)

    missing_shifts = []

    # Vérification systématique dans Google Agenda (pas seulement dans le fichier JSON)
    for shift in shifts:
        unique_id = f"{shift['start']}_{shift['end']}_{shift['title']}"
        print(f"🔎 Vérification dans l'agenda : {shift['raw']}...")

        if is_shift_in_google_calendar(driver, shift):
            print(f"   ✅ Déjà présent dans Google Agenda.")
            if unique_id not in history:
                history.add(unique_id)
                save_history(history)
        else:
            if unique_id in history:
                print(f"   ⚠️ Était marqué comme enregistré dans l'historique mais ABSENT de Google Agenda ! Ré-ajout prévu.")
                history.discard(unique_id)
                save_history(history)
            else:
                print(f"   ➕ Absent de Google Agenda -> à ajouter.")
            missing_shifts.append(shift)

    if not missing_shifts:
        print("\n🎉 Tout est bien présent dans Google Agenda ! Aucun horaire manquant.")
        return

    print(f"\n--- 3. Ajout dans Google Agenda ({len(missing_shifts)} manquant(s)) ---")
    for shift in missing_shifts:
        unique_id = f"{shift['start']}_{shift['end']}_{shift['title']}"
        try:
            create_shift_in_google_calendar(driver, shift)

            # Contrôle final : on vérifie que l'événement est bien apparu dans l'agenda
            if is_shift_in_google_calendar(driver, shift):
                print(f"📅 Ajout confirmé dans Google Agenda : {shift['raw']}")
                history.add(unique_id)
                save_history(history)
            else:
                print(f"❌ ATTENTION : {shift['raw']} n'a pas été détecté après sauvegarde (non ajouté à l'historique).")

        except Exception as e:
            print(f"❌ Erreur sur {shift['raw']} : {e}")


def main():
    driver = None
    try:
        driver = get_stealth_driver()
        shifts = scrape_shifts(driver)
        if shifts:
            sync_with_google_calendar(driver, shifts)
        else:
            print("Aucun horaire à venir trouvé.")
    finally:
        if driver:
            print("Fermeture dans 5 secondes...")
            time.sleep(5)
            try:
                driver.quit()
            except OSError:
                pass


if __name__ == "__main__":
    main()
