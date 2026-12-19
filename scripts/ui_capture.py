"""Takes screenshots of the running app, as the UI results for the notebook.

  python scripts/ui_capture.py http://localhost:8501 /path/to/output_folder

Needs: pip install playwright && playwright install chromium. Set SKYDESK_UI_PASSWORD when the app has a password,
and SKYDESK_CAPTURE_CHROME to use an installed Chrome instead of the downloaded Chromium.
"""
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

LONG = 240_000                      # a real model may need a while


def main(url, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    chrome = os.environ.get('SKYDESK_CAPTURE_CHROME')
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, args=['--no-sandbox']) if chrome else p.chromium.launch(args=['--no-sandbox'])
        pg = browser.new_page(viewport={'width': 1360, 'height': 1500})

        def shot(name):
            pg.screenshot(path=str(out / f'{name}.png'))
            print('saved', name)

        def answered(n):
            pg.wait_for_function(f"document.body.innerText.split('Was this answer helpful?').length - 1 >= {n}", timeout=LONG)
            time.sleep(1.5)

        pg.goto(url)
        password = os.environ.get('SKYDESK_UI_PASSWORD')
        if password:
            pg.get_by_label('Password').fill(password)
            pg.keyboard.press('Enter')
        pg.wait_for_selector('text=Hello! I am SkyDesk', timeout=LONG)
        time.sleep(1.5)
        shot('01_welcome')

        pg.get_by_role('button', name='Ask this').first.click()                      # topic card: bereavement leave
        pg.wait_for_selector('text=SkyDesk is working', timeout=30_000)
        time.sleep(1.2)
        shot('02_progress')
        answered(1)
        pg.locator('summary', has_text=re.compile(r'Sources: \d+ handbook section')).first.click()
        time.sleep(1)
        shot('03_answer_and_sources')

        pg.get_by_role('button', name=re.compile(r'^(If |About:|Explain)')).first.click()   # a suggested follow-up
        answered(2)
        try:
            pg.locator('button[data-testid="stBaseButton-pills"], [data-testid="stFeedback"] button').first.click(timeout=3000)
            time.sleep(1)
        except Exception:
            pass
        shot('04_follow_up_and_feedback')

        pg.get_by_role('button', name='New conversation').click()
        time.sleep(2)
        pg.get_by_role('button', name='Ask this').nth(3).click()                     # topic card: notice for planned leave
        answered(1)
        shot('05_conflict_check')

        pg.get_by_test_id('stChatInputTextArea').fill('hello')
        pg.keyboard.press('Enter')
        pg.wait_for_selector('text=What would you like to know?', timeout=60_000)
        time.sleep(1.5)
        shot('06_two_way_conversation')

        pg.get_by_text('Admin').first.click()
        pg.wait_for_selector('text=Quality monitoring', timeout=60_000)
        time.sleep(2)
        shot('07_admin')
        browser.close()


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
