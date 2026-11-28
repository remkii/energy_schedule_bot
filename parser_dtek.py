


from playwright.sync_api import sync_playwright

URL="https://www.dtek-krem.com.ua/ua/shutdowns"
def parse_data():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(URL,wait_until="domcontentloaded")
        page.wait_for_function(
            "typeof DisconSchedule !== 'undefined' && DisconSchedule.fact",
            timeout=30000,
        )
        fact=page.evaluate("DisconSchedule.fact")
        browser.close()
    print(fact["update"])
    print(fact)
    return fact
