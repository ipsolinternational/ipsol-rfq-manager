import unittest

from ipsol_comms.services.print_utils import (description_items, is_structured, named_description,
                                              readable_chunks, readable_description)


class ReadableDescriptions(unittest.TestCase):
    def test_pipe_spec_becomes_bullets_and_drops_item_name(self):
        d = 'STRAINER 1/2" 800# | Size: 1/2" | Rating: 800# | Body: ASTM A182 F304'
        items = description_items(d, 'STRAINER 1/2" 800#')
        self.assertEqual(items, [("li", 'Size: 1/2"'), ("li", "Rating: 800#"), ("li", "Body: ASTM A182 F304")])
        html = readable_description(d, 'STRAINER 1/2" 800#')
        self.assertIn("<li><b>Size:</b> 1/2\"</li>", html)
        self.assertNotIn("|", html)

    def test_semicolon_spec_keeps_every_value(self):
        d = "Piston solenoid valve; 1\" NPT; orifice 25 mm; Kv 10 m³/h; PTFE seal"
        text = readable_description(d)
        for v in ['1" NPT', "orifice 25 mm", "Kv 10 m³/h", "PTFE seal", "Piston solenoid valve"]:
            self.assertIn(v, text)
        self.assertEqual(text.count("<li>"), 4)

    def test_clean_description_keeps_its_layout(self):
        d = ('<p><b>Type:</b> Burner<br><b>Quantity:</b> 2 sets</p><p style="color:#1f3a6b"><b>&#9656; BOILER DATA'
             '</b></p><ul><li><b>Steam output:</b> 30 TPH</li></ul>')
        self.assertTrue(is_structured(d))
        self.assertEqual(description_items(d), [("p", "Type: Burner"), ("p", "Quantity: 2 sets"),
                                                ("h", "BOILER DATA"), ("li", "Steam output: 30 TPH")])

    def test_plain_line_with_colon_far_in_is_not_bolded(self):
        d = "GLASS GAUZE WEIGHT 50 GM/SQM FOR USE AS VAPOUR BARRIER WITH MASTIC TYPE: 'FOSTER 60.25'"
        self.assertNotIn("<b>", readable_description(d))

    def test_escapes_text(self):
        self.assertIn("NOx &lt; 100 ppm", readable_description("a; b; NOx < 100 ppm"))

    def test_named_description_shows_name_once(self):
        html = named_description("Gate valve 2\" | Class: 150 | Body: WCB | Ends: RF", "Gate valve 2\"", "GV-2")
        self.assertEqual(html.count("Gate valve 2"), 1)
        self.assertTrue(html.startswith('<p style="margin:0 0 2px 0"><b>Gate valve 2"</b></p>'))

    def test_name_equal_to_code_is_not_printed(self):
        self.assertNotIn("<b>FFC 1</b>", named_description("Glass gauze", "FFC 1", "FFC 1"))

    def test_long_spec_is_split_into_blocks(self):
        d = " | ".join(f"Spec {i}: value number {i} with some text" for i in range(40))
        blocks = readable_chunks(d)
        self.assertGreater(len(blocks), 1)
        self.assertTrue(all(b.startswith("<") for b in blocks))


if __name__ == "__main__":
    unittest.main()
