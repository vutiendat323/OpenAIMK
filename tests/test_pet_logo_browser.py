"""The METEK chest mark survives animation and a WebGL context restoration."""

from playwright.sync_api import expect
from test_pet_browser import pet_kiosk


def test_metek_logo_is_on_the_webgl_pet_chest_and_survives_context_restore(svc):
    with pet_kiosk(svc) as (page, _host):
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.evaluate("localStorage.setItem('trendcoffee.character', 'pet')")
        page.reload()
        expect(page.locator(".assistant-pet")).to_have_attribute("data-renderer", "webgl")

        # Navy ink in the chest region. The original dark lamp has no blue letters.
        # Canvas coordinates are normalized so adaptive rendering quality is covered.
        logo_visible = """() => {
            const canvas = document.querySelector('.pet-webgl');
            const {width: w, height: h} = canvas;
            const pixels = canvas.getContext('2d').getImageData(0, 0, w, h).data;
            let navy = 0;
            for (let y = Math.floor(h * .68); y < h * .79; y++)
                for (let x = Math.floor(w * .40); x < w * .60; x++) {
                    const i = (y * w + x) * 4;
                    const [r, g, b, a] = pixels.slice(i, i + 4);
                    if (a > 200 && r < 85 && g < 90 && b > 60 && b > g * 1.6 && b > r * 1.6)
                        navy++;
                }
            return navy >= 5;
        }"""
        page.wait_for_function(logo_visible)
        page.screenshot(path="output/pet/metek-kiosk.png")
        page.locator(".pet-webgl").dblclick()
        expect(page.locator(".pet-webgl")).to_have_attribute("aria-label", "Volt, celebrating")
        expect(page.locator(".pet-webgl")).to_have_attribute(
            "aria-label", "Volt, idle", timeout=7000
        )
        page.wait_for_function(logo_visible)
        page.evaluate("""() => {
            window.petContextLoss = window.petGraphicsCanvas.getContext('webgl2')
                .getExtension('WEBGL_lose_context');
            window.petContextLoss.loseContext();
        }""")
        page.wait_for_function("window.petGraphicsCanvas.getContext('webgl2').isContextLost()")
        page.evaluate("""() => {
            const canvas = document.querySelector('.pet-webgl');
            canvas.getContext('2d').clearRect(0, 0, canvas.width, canvas.height);
        }""")
        assert not page.evaluate(logo_visible)
        page.evaluate("window.petContextLoss.restoreContext()")
        page.wait_for_function("!window.petGraphicsCanvas.getContext('webgl2').isContextLost()")
        page.wait_for_function(logo_visible)
        assert not errors, errors
