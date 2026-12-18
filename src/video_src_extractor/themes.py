"""Theme definitions, palettes, and dynamic QSS stylesheet builder."""

from __future__ import annotations

from dataclasses import dataclass

from .models import ExtractionStatus

DEFAULT_THEME_ID = "emerald"
DEFAULT_THEME_MODE = "dark"
VALID_THEME_MODES = ("dark", "light")


@dataclass(frozen=True)
class ThemePalette:
    """Complete color token palette for one theme mode (dark or light)."""

    # Metadata
    theme_id: str
    name: str
    mode: str

    # Surfaces
    bg_window: str
    bg_card: str
    bg_surface: str
    bg_surface_hover: str
    bg_toolbar: str
    bg_input: str
    bg_elevated: str
    bg_elevated_hover: str
    bg_active: str
    bg_troubleshoot: str
    bg_video: str
    placeholder_grad_start: str
    placeholder_grad_end: str
    divider: str

    # Borders
    border_card: str
    border_surface: str
    border_surface_hover: str
    border_input: str
    border_elevated: str
    border_elevated_hover: str
    border_disabled: str
    border_troubleshoot: str
    border_tab_active: str
    border_checkbox: str

    # Typography
    text_primary: str
    text_body: str
    text_secondary: str
    text_muted: str
    text_checkbox: str
    text_disabled: str
    text_on_accent: str

    # Accent / Brand
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_bright: str
    accent_bright_hover: str
    accent_disabled_bg: str
    accent_disabled_fg: str
    brand_grad_start: str
    brand_grad_end: str
    brand_border: str

    # Semantic / Chips / Pills
    accent_soft_bg: str
    accent_soft_bg_hover: str
    accent_soft_fg: str
    accent_soft_border: str
    header_chip_active_fg: str
    success_bg: str
    success_hover_bg: str
    success_fg: str
    success_border: str
    warning_bg: str
    warning_fg: str
    warning_border: str
    danger_bg: str
    danger_fg: str
    danger_border: str
    neutral_pill_bg: str
    neutral_pill_fg: str
    neutral_pill_border: str

    @property
    def is_dark(self) -> bool:
        """Return True when this palette represents a dark mode theme."""
        return self.mode == "dark"


@dataclass(frozen=True)
class ThemeDefinition:
    """Named theme pairing a dark and a light ThemePalette."""

    theme_id: str
    name: str
    description: str
    dark: ThemePalette
    light: ThemePalette

    def for_mode(self, mode: str) -> ThemePalette:
        """Return the palette matching 'light' or 'dark' (defaulting to dark)."""
        return self.light if mode == "light" else self.dark


def _build_theme_pack() -> tuple[ThemeDefinition, ...]:
    return (
        ThemeDefinition(
            theme_id="emerald",
            name="Emerald",
            description="Signature deep forest emerald with crisp mint highlights",
            dark=ThemePalette(
                theme_id="emerald",
                name="Emerald",
                mode="dark",
                bg_window="#07120E",
                bg_card="#0D1D17",
                bg_surface="#0A1712",
                bg_surface_hover="#0F221A",
                bg_toolbar="#091510",
                bg_input="#081410",
                bg_elevated="#132A21",
                bg_elevated_hover="#1B3B2E",
                bg_active="#163327",
                bg_troubleshoot="#0F241C",
                bg_video="#040B08",
                placeholder_grad_start="#0F241B",
                placeholder_grad_end="#07120E",
                divider="#162E24",
                border_card="#1B382C",
                border_surface="#173126",
                border_surface_hover="#254E3E",
                border_input="#1F3E31",
                border_elevated="#224738",
                border_elevated_hover="#2E604C",
                border_disabled="#162E24",
                border_troubleshoot="#214637",
                border_tab_active="#285744",
                border_checkbox="#254A3B",
                text_primary="#ECFDF5",
                text_body="#D1E7DC",
                text_secondary="#8DB5A2",
                text_muted="#6F9986",
                text_checkbox="#B7D4C5",
                text_disabled="#527364",
                text_on_accent="#FFFFFF",
                accent="#15803D",
                accent_hover="#16A34A",
                accent_pressed="#166534",
                accent_bright="#22C55E",
                accent_bright_hover="#4ADE80",
                accent_disabled_bg="#1B3127",
                accent_disabled_fg="#6B8E7C",
                brand_grad_start="#15803D",
                brand_grad_end="#10B981",
                brand_border="#34D399",
                accent_soft_bg="#0E3A2A",
                accent_soft_bg_hover="#164E38",
                accent_soft_fg="#6EE7B7",
                accent_soft_border="#10B981",
                header_chip_active_fg="#A7F3D0",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#3F2A08",
                warning_fg="#FCD34D",
                warning_border="#B45309",
                danger_bg="#450A18",
                danger_fg="#FDA4AF",
                danger_border="#E11D48",
                neutral_pill_bg="#132A21",
                neutral_pill_fg="#B7D4C5",
                neutral_pill_border="#2E5443",
            ),
            light=ThemePalette(
                theme_id="emerald",
                name="Emerald",
                mode="light",
                bg_window="#F1F8F4",
                bg_card="#FFFFFF",
                bg_surface="#F6FBF8",
                bg_surface_hover="#EBF5EF",
                bg_toolbar="#EEF7F2",
                bg_input="#FFFFFF",
                bg_elevated="#E4F2EA",
                bg_elevated_hover="#D4EADD",
                bg_active="#DCF2E5",
                bg_troubleshoot="#EEF7F2",
                bg_video="#07120E",
                placeholder_grad_start="#E4F2EA",
                placeholder_grad_end="#D3E9DC",
                divider="#D7E7DE",
                border_card="#C8DFD1",
                border_surface="#D2E6DA",
                border_surface_hover="#86C4A1",
                border_input="#BBD6C6",
                border_elevated="#BBD6C6",
                border_elevated_hover="#7BBF98",
                border_disabled="#D7E7DE",
                border_troubleshoot="#BCE0CA",
                border_tab_active="#65B889",
                border_checkbox="#8CBFA1",
                text_primary="#0D241B",
                text_body="#1E4032",
                text_secondary="#3D6755",
                text_muted="#557E6C",
                text_checkbox="#254C3C",
                text_disabled="#8AA899",
                text_on_accent="#FFFFFF",
                accent="#15803D",
                accent_hover="#16A34A",
                accent_pressed="#166534",
                accent_bright="#16A34A",
                accent_bright_hover="#22C55E",
                accent_disabled_bg="#D9E8DF",
                accent_disabled_fg="#7B9B8A",
                brand_grad_start="#15803D",
                brand_grad_end="#10B981",
                brand_border="#059669",
                accent_soft_bg="#DCFCE7",
                accent_soft_bg_hover="#BBF7D0",
                accent_soft_fg="#14532D",
                accent_soft_border="#4ADE80",
                header_chip_active_fg="#14532D",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#F59E0B",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#FB7185",
                neutral_pill_bg="#E4F2EA",
                neutral_pill_fg="#1E4032",
                neutral_pill_border="#A7CDB8",
            ),
        ),
        ThemeDefinition(
            theme_id="ocean",
            name="Ocean",
            description="Deep marine sapphire with crisp sky cyan accents",
            dark=ThemePalette(
                theme_id="ocean",
                name="Ocean",
                mode="dark",
                bg_window="#071019",
                bg_card="#0C1A28",
                bg_surface="#0A1520",
                bg_surface_hover="#102132",
                bg_toolbar="#09131E",
                bg_input="#08111B",
                bg_elevated="#12263A",
                bg_elevated_hover="#1A3550",
                bg_active="#152E47",
                bg_troubleshoot="#0E2031",
                bg_video="#04090F",
                placeholder_grad_start="#0E2133",
                placeholder_grad_end="#071019",
                divider="#162D44",
                border_card="#1A3550",
                border_surface="#162E45",
                border_surface_hover="#244B70",
                border_input="#1D3C5A",
                border_elevated="#214364",
                border_elevated_hover="#2D5B87",
                border_disabled="#162D44",
                border_troubleshoot="#204160",
                border_tab_active="#28537C",
                border_checkbox="#254A6D",
                text_primary="#EFF6FF",
                text_body="#CDE0F5",
                text_secondary="#8DB2D6",
                text_muted="#6E94BA",
                text_checkbox="#B5D0EA",
                text_disabled="#516F8D",
                text_on_accent="#FFFFFF",
                accent="#0369A1",
                accent_hover="#0284C7",
                accent_pressed="#075985",
                accent_bright="#38BDF8",
                accent_bright_hover="#7DD3FC",
                accent_disabled_bg="#182C3F",
                accent_disabled_fg="#6985A0",
                brand_grad_start="#0369A1",
                brand_grad_end="#0EA5E9",
                brand_border="#38BDF8",
                accent_soft_bg="#0C304B",
                accent_soft_bg_hover="#134266",
                accent_soft_fg="#7DD3FC",
                accent_soft_border="#0EA5E9",
                header_chip_active_fg="#BAE6FD",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#3F2A08",
                warning_fg="#FCD34D",
                warning_border="#B45309",
                danger_bg="#450A18",
                danger_fg="#FDA4AF",
                danger_border="#E11D48",
                neutral_pill_bg="#12263A",
                neutral_pill_fg="#B5D0EA",
                neutral_pill_border="#2B5074",
            ),
            light=ThemePalette(
                theme_id="ocean",
                name="Ocean",
                mode="light",
                bg_window="#F1F7FC",
                bg_card="#FFFFFF",
                bg_surface="#F6FAFE",
                bg_surface_hover="#EAF3FB",
                bg_toolbar="#EDF5FC",
                bg_input="#FFFFFF",
                bg_elevated="#E2EFFA",
                bg_elevated_hover="#D0E5F7",
                bg_active="#D8ECFC",
                bg_troubleshoot="#EDF5FC",
                bg_video="#071019",
                placeholder_grad_start="#E2EFFA",
                placeholder_grad_end="#CEE4F7",
                divider="#D3E4F2",
                border_card="#C4DBEE",
                border_surface="#CEE2F3",
                border_surface_hover="#7BB6E6",
                border_input="#B8D4EB",
                border_elevated="#B8D4EB",
                border_elevated_hover="#6EAEE3",
                border_disabled="#D3E4F2",
                border_troubleshoot="#B9D7F0",
                border_tab_active="#57A3E0",
                border_checkbox="#83B6DF",
                text_primary="#0C2236",
                text_body="#1D3D5A",
                text_secondary="#3B6286",
                text_muted="#53799C",
                text_checkbox="#23496B",
                text_disabled="#88A1B8",
                text_on_accent="#FFFFFF",
                accent="#0369A1",
                accent_hover="#0284C7",
                accent_pressed="#075985",
                accent_bright="#0284C7",
                accent_bright_hover="#0EA5E9",
                accent_disabled_bg="#D6E5F2",
                accent_disabled_fg="#7692AC",
                brand_grad_start="#0369A1",
                brand_grad_end="#0EA5E9",
                brand_border="#0284C7",
                accent_soft_bg="#E0F2FE",
                accent_soft_bg_hover="#BAE6FD",
                accent_soft_fg="#0C4A6E",
                accent_soft_border="#38BDF8",
                header_chip_active_fg="#0C4A6E",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#F59E0B",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#FB7185",
                neutral_pill_bg="#E2EFFA",
                neutral_pill_fg="#1D3D5A",
                neutral_pill_border="#A2C6E4",
            ),
        ),
        ThemeDefinition(
            theme_id="amethyst",
            name="Amethyst",
            description="Royal twilight violet with luminous orchid highlights",
            dark=ThemePalette(
                theme_id="amethyst",
                name="Amethyst",
                mode="dark",
                bg_window="#0E0917",
                bg_card="#181026",
                bg_surface="#130C1E",
                bg_surface_hover="#1D142E",
                bg_toolbar="#110B1B",
                bg_input="#0F0A18",
                bg_elevated="#241838",
                bg_elevated_hover="#31214B",
                bg_active="#2B1D43",
                bg_troubleshoot="#1A1229",
                bg_video="#07040C",
                placeholder_grad_start="#1F1532",
                placeholder_grad_end="#0E0917",
                divider="#2A1C41",
                border_card="#33224E",
                border_surface="#2B1D43",
                border_surface_hover="#4B3273",
                border_input="#3A2758",
                border_elevated="#422C64",
                border_elevated_hover="#5A3D87",
                border_disabled="#2A1C41",
                border_troubleshoot="#3B285A",
                border_tab_active="#52377C",
                border_checkbox="#49316E",
                text_primary="#F5F3FF",
                text_body="#DDD6FE",
                text_secondary="#AE9AD6",
                text_muted="#8E79B8",
                text_checkbox="#C8B9EB",
                text_disabled="#6A598C",
                text_on_accent="#FFFFFF",
                accent="#7C3AED",
                accent_hover="#8B5CF6",
                accent_pressed="#6D28D9",
                accent_bright="#A855F7",
                accent_bright_hover="#C084FC",
                accent_disabled_bg="#261C38",
                accent_disabled_fg="#8475A3",
                brand_grad_start="#6D28D9",
                brand_grad_end="#A855F7",
                brand_border="#C084FC",
                accent_soft_bg="#2E1A4E",
                accent_soft_bg_hover="#3D2466",
                accent_soft_fg="#D8B4FE",
                accent_soft_border="#A855F7",
                header_chip_active_fg="#E9D5FF",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#3F2A08",
                warning_fg="#FCD34D",
                warning_border="#B45309",
                danger_bg="#450A18",
                danger_fg="#FDA4AF",
                danger_border="#E11D48",
                neutral_pill_bg="#241838",
                neutral_pill_fg="#C8B9EB",
                neutral_pill_border="#4B3470",
            ),
            light=ThemePalette(
                theme_id="amethyst",
                name="Amethyst",
                mode="light",
                bg_window="#F6F3FC",
                bg_card="#FFFFFF",
                bg_surface="#FAF8FE",
                bg_surface_hover="#EFE9FA",
                bg_toolbar="#F2EDFB",
                bg_input="#FFFFFF",
                bg_elevated="#EAE2F8",
                bg_elevated_hover="#DCD0F4",
                bg_active="#E4D9F9",
                bg_troubleshoot="#F2EDFB",
                bg_video="#0E0917",
                placeholder_grad_start="#EAE2F8",
                placeholder_grad_end="#DCD0F4",
                divider="#DFD5F2",
                border_card="#D3C4EC",
                border_surface="#DDD1F2",
                border_surface_hover="#A687DF",
                border_input="#CBB9E8",
                border_elevated="#CBB9E8",
                border_elevated_hover="#9977DA",
                border_disabled="#DFD5F2",
                border_troubleshoot="#CEBCEB",
                border_tab_active="#8C67D4",
                border_checkbox="#A589DC",
                text_primary="#1E1236",
                text_body="#362458",
                text_secondary="#5B4485",
                text_muted="#735C9E",
                text_checkbox="#422E69",
                text_disabled="#9F90BD",
                text_on_accent="#FFFFFF",
                accent="#7C3AED",
                accent_hover="#6D28D9",
                accent_pressed="#5B21B6",
                accent_bright="#7C3AED",
                accent_bright_hover="#8B5CF6",
                accent_disabled_bg="#E2DAF0",
                accent_disabled_fg="#8E80A8",
                brand_grad_start="#6D28D9",
                brand_grad_end="#9333EA",
                brand_border="#7C3AED",
                accent_soft_bg="#F3E8FF",
                accent_soft_bg_hover="#E9D5FF",
                accent_soft_fg="#581C87",
                accent_soft_border="#C084FC",
                header_chip_active_fg="#581C87",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#F59E0B",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#FB7185",
                neutral_pill_bg="#EAE2F8",
                neutral_pill_fg="#362458",
                neutral_pill_border="#BBA6E3",
            ),
        ),
        ThemeDefinition(
            theme_id="crimson",
            name="Crimson",
            description="Velvet ruby cinema dark with rose-coral highlights",
            dark=ThemePalette(
                theme_id="crimson",
                name="Crimson",
                mode="dark",
                bg_window="#16090C",
                bg_card="#231015",
                bg_surface="#1C0C10",
                bg_surface_hover="#2A1319",
                bg_toolbar="#1A0B0F",
                bg_input="#17090D",
                bg_elevated="#33171F",
                bg_elevated_hover="#441F29",
                bg_active="#3D1B24",
                bg_troubleshoot="#261117",
                bg_video="#0C0406",
                placeholder_grad_start="#2B131A",
                placeholder_grad_end="#16090C",
                divider="#3A1A23",
                border_card="#46202B",
                border_surface="#3B1B24",
                border_surface_hover="#662E3D",
                border_input="#4F2430",
                border_elevated="#592836",
                border_elevated_hover="#7A3649",
                border_disabled="#3A1A23",
                border_troubleshoot="#522532",
                border_tab_active="#703244",
                border_checkbox="#612C3B",
                text_primary="#FFF1F2",
                text_body="#F8D4DA",
                text_secondary="#D49AA4",
                text_muted="#B37883",
                text_checkbox="#E8B8C0",
                text_disabled="#875962",
                text_on_accent="#FFFFFF",
                accent="#BE123C",
                accent_hover="#E11D48",
                accent_pressed="#9F1239",
                accent_bright="#FB7185",
                accent_bright_hover="#FDA4AF",
                accent_disabled_bg="#361B22",
                accent_disabled_fg="#9A727B",
                brand_grad_start="#9F1239",
                brand_grad_end="#E11D48",
                brand_border="#FB7185",
                accent_soft_bg="#471322",
                accent_soft_bg_hover="#5C192C",
                accent_soft_fg="#FDA4AF",
                accent_soft_border="#F43F5E",
                header_chip_active_fg="#FECDD3",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#3F2A08",
                warning_fg="#FCD34D",
                warning_border="#B45309",
                danger_bg="#4C0B1B",
                danger_fg="#FDA4AF",
                danger_border="#FB7185",
                neutral_pill_bg="#33171F",
                neutral_pill_fg="#E8B8C0",
                neutral_pill_border="#632E3D",
            ),
            light=ThemePalette(
                theme_id="crimson",
                name="Crimson",
                mode="light",
                bg_window="#FCF3F5",
                bg_card="#FFFFFF",
                bg_surface="#FDF7F8",
                bg_surface_hover="#F9E9ED",
                bg_toolbar="#FAEEF1",
                bg_input="#FFFFFF",
                bg_elevated="#F7E1E6",
                bg_elevated_hover="#F0CFD7",
                bg_active="#F5D9E0",
                bg_troubleshoot="#FAEEF1",
                bg_video="#16090C",
                placeholder_grad_start="#F7E1E6",
                placeholder_grad_end="#F0CED6",
                divider="#EED5DC",
                border_card="#E6C3CC",
                border_surface="#ECD0D8",
                border_surface_hover="#DB859A",
                border_input="#DFB6C1",
                border_elevated="#DFB6C1",
                border_elevated_hover="#D4748B",
                border_disabled="#EED5DC",
                border_troubleshoot="#E5BAC6",
                border_tab_active="#CC617B",
                border_checkbox="#D48B9D",
                text_primary="#340D17",
                text_body="#541F2D",
                text_secondary="#7F4152",
                text_muted="#99596A",
                text_checkbox="#612837",
                text_disabled="#B88D98",
                text_on_accent="#FFFFFF",
                accent="#BE123C",
                accent_hover="#E11D48",
                accent_pressed="#9F1239",
                accent_bright="#E11D48",
                accent_bright_hover="#F43F5E",
                accent_disabled_bg="#EEDAE0",
                accent_disabled_fg="#A67D88",
                brand_grad_start="#9F1239",
                brand_grad_end="#E11D48",
                brand_border="#BE123C",
                accent_soft_bg="#FFE4E6",
                accent_soft_bg_hover="#FECDD3",
                accent_soft_fg="#881337",
                accent_soft_border="#FB7185",
                header_chip_active_fg="#881337",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#F59E0B",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#E11D48",
                neutral_pill_bg="#F7E1E6",
                neutral_pill_fg="#541F2D",
                neutral_pill_border="#DBA7B5",
            ),
        ),
        ThemeDefinition(
            theme_id="amber",
            name="Amber",
            description="Warm espresso bronze with molten gold accents",
            dark=ThemePalette(
                theme_id="amber",
                name="Amber",
                mode="dark",
                bg_window="#140F07",
                bg_card="#21190D",
                bg_surface="#1A140A",
                bg_surface_hover="#281E10",
                bg_toolbar="#181209",
                bg_input="#151008",
                bg_elevated="#302413",
                bg_elevated_hover="#41301A",
                bg_active="#392A17",
                bg_troubleshoot="#241B0E",
                bg_video="#0B0804",
                placeholder_grad_start="#291F10",
                placeholder_grad_end="#140F07",
                divider="#372916",
                border_card="#43321B",
                border_surface="#382A17",
                border_surface_hover="#634926",
                border_input="#4C391F",
                border_elevated="#564023",
                border_elevated_hover="#765830",
                border_disabled="#372916",
                border_troubleshoot="#4F3B20",
                border_tab_active="#6D512C",
                border_checkbox="#5E4627",
                text_primary="#FFFBEB",
                text_body="#F5E6C4",
                text_secondary="#CEB584",
                text_muted="#AD9364",
                text_checkbox="#E6D2A7",
                text_disabled="#826E4B",
                text_on_accent="#FFFFFF",
                accent="#B45309",
                accent_hover="#D97706",
                accent_pressed="#92400E",
                accent_bright="#F59E0B",
                accent_bright_hover="#FBBF24",
                accent_disabled_bg="#332818",
                accent_disabled_fg="#968468",
                brand_grad_start="#92400E",
                brand_grad_end="#D97706",
                brand_border="#FBBF24",
                accent_soft_bg="#3D280A",
                accent_soft_bg_hover="#52360E",
                accent_soft_fg="#FCD34D",
                accent_soft_border="#F59E0B",
                header_chip_active_fg="#FDE68A",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#422C08",
                warning_fg="#FDE047",
                warning_border="#EAB308",
                danger_bg="#450A18",
                danger_fg="#FDA4AF",
                danger_border="#E11D48",
                neutral_pill_bg="#302413",
                neutral_pill_fg="#E6D2A7",
                neutral_pill_border="#604827",
            ),
            light=ThemePalette(
                theme_id="amber",
                name="Amber",
                mode="light",
                bg_window="#FCF8F0",
                bg_card="#FFFFFF",
                bg_surface="#FDFBF5",
                bg_surface_hover="#F8EFE0",
                bg_toolbar="#FAF3E7",
                bg_input="#FFFFFF",
                bg_elevated="#F5E9D4",
                bg_elevated_hover="#EDD9BA",
                bg_active="#F3E2C5",
                bg_troubleshoot="#FAF3E7",
                bg_video="#140F07",
                placeholder_grad_start="#F5E9D4",
                placeholder_grad_end="#ECD9B9",
                divider="#ECDEC6",
                border_card="#E3CFB0",
                border_surface="#EADBC1",
                border_surface_hover="#D4A359",
                border_input="#DCC39D",
                border_elevated="#DCC39D",
                border_elevated_hover="#C99242",
                border_disabled="#ECDEC6",
                border_troubleshoot="#E2C9A2",
                border_tab_active="#BF8430",
                border_checkbox="#C9A56D",
                text_primary="#2E1D07",
                text_body="#4B3314",
                text_secondary="#75552A",
                text_muted="#8F6C3E",
                text_checkbox="#573C1A",
                text_disabled="#B09B7D",
                text_on_accent="#FFFFFF",
                accent="#B45309",
                accent_hover="#D97706",
                accent_pressed="#92400E",
                accent_bright="#D97706",
                accent_bright_hover="#F59E0B",
                accent_disabled_bg="#ECE1CE",
                accent_disabled_fg="#A18E72",
                brand_grad_start="#92400E",
                brand_grad_end="#D97706",
                brand_border="#B45309",
                accent_soft_bg="#FEF3C7",
                accent_soft_bg_hover="#FDE68A",
                accent_soft_fg="#78350F",
                accent_soft_border="#F59E0B",
                header_chip_active_fg="#78350F",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#D97706",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#FB7185",
                neutral_pill_bg="#F5E9D4",
                neutral_pill_fg="#4B3314",
                neutral_pill_border="#D4B586",
            ),
        ),
        ThemeDefinition(
            theme_id="teal",
            name="Teal",
            description="Nordic fjord lagoon with bright seafoam cyan",
            dark=ThemePalette(
                theme_id="teal",
                name="Teal",
                mode="dark",
                bg_window="#061314",
                bg_card="#0C2022",
                bg_surface="#09191B",
                bg_surface_hover="#0F272A",
                bg_toolbar="#081718",
                bg_input="#071416",
                bg_elevated="#122F33",
                bg_elevated_hover="#1A4146",
                bg_active="#15383D",
                bg_troubleshoot="#0E2528",
                bg_video="#030B0C",
                placeholder_grad_start="#0F282B",
                placeholder_grad_end="#061314",
                divider="#153337",
                border_card="#1A3E43",
                border_surface="#163539",
                border_surface_hover="#24575E",
                border_input="#1E464B",
                border_elevated="#214E54",
                border_elevated_hover="#2D6971",
                border_disabled="#153337",
                border_troubleshoot="#204A50",
                border_tab_active="#285F66",
                border_checkbox="#25545A",
                text_primary="#F0FDFA",
                text_body="#CCF0EC",
                text_secondary="#88BFB9",
                text_muted="#699F99",
                text_checkbox="#B0DDD8",
                text_disabled="#4E7873",
                text_on_accent="#FFFFFF",
                accent="#0F766E",
                accent_hover="#0D9488",
                accent_pressed="#115E59",
                accent_bright="#14B8A6",
                accent_bright_hover="#2DD4BF",
                accent_disabled_bg="#183235",
                accent_disabled_fg="#668C8F",
                brand_grad_start="#0F766E",
                brand_grad_end="#14B8A6",
                brand_border="#2DD4BF",
                accent_soft_bg="#0C3A38",
                accent_soft_bg_hover="#124E4B",
                accent_soft_fg="#5EEAD4",
                accent_soft_border="#14B8A6",
                header_chip_active_fg="#99F6E4",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#3F2A08",
                warning_fg="#FCD34D",
                warning_border="#B45309",
                danger_bg="#450A18",
                danger_fg="#FDA4AF",
                danger_border="#E11D48",
                neutral_pill_bg="#122F33",
                neutral_pill_fg="#B0DDD8",
                neutral_pill_border="#2B5D63",
            ),
            light=ThemePalette(
                theme_id="teal",
                name="Teal",
                mode="light",
                bg_window="#F0FAFA",
                bg_card="#FFFFFF",
                bg_surface="#F5FCFC",
                bg_surface_hover="#E6F6F6",
                bg_toolbar="#ECF8F8",
                bg_input="#FFFFFF",
                bg_elevated="#DFF2F2",
                bg_elevated_hover="#CDE9E9",
                bg_active="#D6F0F0",
                bg_troubleshoot="#ECF8F8",
                bg_video="#061314",
                placeholder_grad_start="#DFF2F2",
                placeholder_grad_end="#CCE8E8",
                divider="#D0E8E8",
                border_card="#BFE0E0",
                border_surface="#CBE6E6",
                border_surface_hover="#6DC2C2",
                border_input="#B3D9D9",
                border_elevated="#B3D9D9",
                border_elevated_hover="#5CB6B6",
                border_disabled="#D0E8E8",
                border_troubleshoot="#B6DEDE",
                border_tab_active="#4AA8A8",
                border_checkbox="#7CC0C0",
                text_primary="#0B2729",
                text_body="#1B4346",
                text_secondary="#396B6F",
                text_muted="#508387",
                text_checkbox="#214F53",
                text_disabled="#84A8AB",
                text_on_accent="#FFFFFF",
                accent="#0F766E",
                accent_hover="#0D9488",
                accent_pressed="#115E59",
                accent_bright="#0D9488",
                accent_bright_hover="#14B8A6",
                accent_disabled_bg="#D4E8E8",
                accent_disabled_fg="#759B9E",
                brand_grad_start="#0F766E",
                brand_grad_end="#14B8A6",
                brand_border="#0D9488",
                accent_soft_bg="#CCFBF1",
                accent_soft_bg_hover="#99F6E4",
                accent_soft_fg="#134E4A",
                accent_soft_border="#2DD4BF",
                header_chip_active_fg="#134E4A",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#F59E0B",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#FB7185",
                neutral_pill_bg="#DFF2F2",
                neutral_pill_fg="#1B4346",
                neutral_pill_border="#9ECFCE",
            ),
        ),
        ThemeDefinition(
            theme_id="sunset",
            name="Sunset",
            description="Charcoal ember dark with glowing tangerine highlights",
            dark=ThemePalette(
                theme_id="sunset",
                name="Sunset",
                mode="dark",
                bg_window="#160C08",
                bg_card="#24140E",
                bg_surface="#1D100B",
                bg_surface_hover="#2C1811",
                bg_toolbar="#1A0E0A",
                bg_input="#170C08",
                bg_elevated="#361E15",
                bg_elevated_hover="#48281C",
                bg_active="#402318",
                bg_troubleshoot="#281610",
                bg_video="#0C0604",
                placeholder_grad_start="#2E1911",
                placeholder_grad_end="#160C08",
                divider="#3D2218",
                border_card="#4A291D",
                border_surface="#3F2318",
                border_surface_hover="#6E3C2A",
                border_input="#542E20",
                border_elevated="#5F3424",
                border_elevated_hover="#834832",
                border_disabled="#3D2218",
                border_troubleshoot="#573022",
                border_tab_active="#79432F",
                border_checkbox="#683928",
                text_primary="#FFF7ED",
                text_body="#F9DFCC",
                text_secondary="#D8A78B",
                text_muted="#B88569",
                text_checkbox="#ECC4AC",
                text_disabled="#8A634E",
                text_on_accent="#FFFFFF",
                accent="#C2410C",
                accent_hover="#EA580C",
                accent_pressed="#9A3412",
                accent_bright="#FB923C",
                accent_bright_hover="#FDBA74",
                accent_disabled_bg="#38221A",
                accent_disabled_fg="#9E7C6B",
                brand_grad_start="#9A3412",
                brand_grad_end="#EA580C",
                brand_border="#FB923C",
                accent_soft_bg="#451D0D",
                accent_soft_bg_hover="#5C2711",
                accent_soft_fg="#FDBA74",
                accent_soft_border="#F97316",
                header_chip_active_fg="#FED7AA",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#3F2A08",
                warning_fg="#FCD34D",
                warning_border="#B45309",
                danger_bg="#450A18",
                danger_fg="#FDA4AF",
                danger_border="#E11D48",
                neutral_pill_bg="#361E15",
                neutral_pill_fg="#ECC4AC",
                neutral_pill_border="#6B3D2C",
            ),
            light=ThemePalette(
                theme_id="sunset",
                name="Sunset",
                mode="light",
                bg_window="#FCF5F0",
                bg_card="#FFFFFF",
                bg_surface="#FDF9F6",
                bg_surface_hover="#F9ECE3",
                bg_toolbar="#FAF0E9",
                bg_input="#FFFFFF",
                bg_elevated="#F7E3D6",
                bg_elevated_hover="#F0D2BF",
                bg_active="#F5DAC9",
                bg_troubleshoot="#FAF0E9",
                bg_video="#160C08",
                placeholder_grad_start="#F7E3D6",
                placeholder_grad_end="#EED1BE",
                divider="#EED9CC",
                border_card="#E6C7B5",
                border_surface="#ECD3C4",
                border_surface_hover="#DB9167",
                border_input="#DFB9A2",
                border_elevated="#DFB9A2",
                border_elevated_hover="#D47E4D",
                border_disabled="#EED9CC",
                border_troubleshoot="#E5BFA9",
                border_tab_active="#CC6E39",
                border_checkbox="#D49572",
                text_primary="#34160A",
                text_body="#552917",
                text_secondary="#804A34",
                text_muted="#9B624B",
                text_checkbox="#62321E",
                text_disabled="#B89484",
                text_on_accent="#FFFFFF",
                accent="#C2410C",
                accent_hover="#EA580C",
                accent_pressed="#9A3412",
                accent_bright="#EA580C",
                accent_bright_hover="#F97316",
                accent_disabled_bg="#EEDFD6",
                accent_disabled_fg="#A68574",
                brand_grad_start="#9A3412",
                brand_grad_end="#EA580C",
                brand_border="#C2410C",
                accent_soft_bg="#FFEDD5",
                accent_soft_bg_hover="#FED7AA",
                accent_soft_fg="#7C2D12",
                accent_soft_border="#FB923C",
                header_chip_active_fg="#7C2D12",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#F59E0B",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#FB7185",
                neutral_pill_bg="#F7E3D6",
                neutral_pill_fg="#552917",
                neutral_pill_border="#DBAD92",
            ),
        ),
        ThemeDefinition(
            theme_id="indigo",
            name="Indigo",
            description="Midnight cobalt studio with electric periwinkle accents",
            dark=ThemePalette(
                theme_id="indigo",
                name="Indigo",
                mode="dark",
                bg_window="#080B19",
                bg_card="#10162D",
                bg_surface="#0C1124",
                bg_surface_hover="#141C3A",
                bg_toolbar="#0B0F20",
                bg_input="#090D1C",
                bg_elevated="#172042",
                bg_elevated_hover="#202D5C",
                bg_active="#1B264F",
                bg_troubleshoot="#121933",
                bg_video="#04060E",
                placeholder_grad_start="#141C3B",
                placeholder_grad_end="#080B19",
                divider="#1B2447",
                border_card="#212D57",
                border_surface="#1C264A",
                border_surface_hover="#314280",
                border_input="#263363",
                border_elevated="#2B3A70",
                border_elevated_hover="#3D519B",
                border_disabled="#1B2447",
                border_troubleshoot="#283668",
                border_tab_active="#36498B",
                border_checkbox="#31427D",
                text_primary="#EEF2FF",
                text_body="#D2DAFA",
                text_secondary="#95A4DE",
                text_muted="#7584C2",
                text_checkbox="#BCC6F0",
                text_disabled="#566394",
                text_on_accent="#FFFFFF",
                accent="#4338CA",
                accent_hover="#4F46E5",
                accent_pressed="#3730A3",
                accent_bright="#818CF8",
                accent_bright_hover="#A5B4FC",
                accent_disabled_bg="#1B213B",
                accent_disabled_fg="#6F79A6",
                brand_grad_start="#3730A3",
                brand_grad_end="#6366F1",
                brand_border="#818CF8",
                accent_soft_bg="#1D2259",
                accent_soft_bg_hover="#272E78",
                accent_soft_fg="#A5B4FC",
                accent_soft_border="#6366F1",
                header_chip_active_fg="#C7D2FE",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#3F2A08",
                warning_fg="#FCD34D",
                warning_border="#B45309",
                danger_bg="#450A18",
                danger_fg="#FDA4AF",
                danger_border="#E11D48",
                neutral_pill_bg="#172042",
                neutral_pill_fg="#BCC6F0",
                neutral_pill_border="#354682",
            ),
            light=ThemePalette(
                theme_id="indigo",
                name="Indigo",
                mode="light",
                bg_window="#F2F4FC",
                bg_card="#FFFFFF",
                bg_surface="#F7F8FE",
                bg_surface_hover="#EAEEFB",
                bg_toolbar="#EEF1FC",
                bg_input="#FFFFFF",
                bg_elevated="#E2E7FA",
                bg_elevated_hover="#D1D9F6",
                bg_active="#DAE1FA",
                bg_troubleshoot="#EEF1FC",
                bg_video="#080B19",
                placeholder_grad_start="#E2E7FA",
                placeholder_grad_end="#D0D8F5",
                divider="#D4DCF2",
                border_card="#C4CEEE",
                border_surface="#CED6F2",
                border_surface_hover="#8597E3",
                border_input="#B8C4EB",
                border_elevated="#B8C4EB",
                border_elevated_hover="#7488DF",
                border_disabled="#D4DCF2",
                border_troubleshoot="#BCC7EE",
                border_tab_active="#6378D8",
                border_checkbox="#8A9ADC",
                text_primary="#111838",
                text_body="#232D5E",
                text_secondary="#45538F",
                text_muted="#5C6AA6",
                text_checkbox="#2D3970",
                text_disabled="#8C96C2",
                text_on_accent="#FFFFFF",
                accent="#4338CA",
                accent_hover="#4F46E5",
                accent_pressed="#3730A3",
                accent_bright="#4F46E5",
                accent_bright_hover="#6366F1",
                accent_disabled_bg="#D8DEF2",
                accent_disabled_fg="#7D87AD",
                brand_grad_start="#3730A3",
                brand_grad_end="#6366F1",
                brand_border="#4F46E5",
                accent_soft_bg="#E0E7FF",
                accent_soft_bg_hover="#C7D2FE",
                accent_soft_fg="#312E81",
                accent_soft_border="#818CF8",
                header_chip_active_fg="#312E81",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#F59E0B",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#FB7185",
                neutral_pill_bg="#E2E7FA",
                neutral_pill_fg="#232D5E",
                neutral_pill_border="#A5B3E3",
            ),
        ),
        ThemeDefinition(
            theme_id="rosewood",
            name="Rosewood",
            description="Dusky plum-berry dark with bright magenta highlights",
            dark=ThemePalette(
                theme_id="rosewood",
                name="Rosewood",
                mode="dark",
                bg_window="#160A14",
                bg_card="#241121",
                bg_surface="#1C0D1A",
                bg_surface_hover="#2B1428",
                bg_toolbar="#1A0C18",
                bg_input="#170A15",
                bg_elevated="#341831",
                bg_elevated_hover="#462142",
                bg_active="#3E1D3B",
                bg_troubleshoot="#271225",
                bg_video="#0C050B",
                placeholder_grad_start="#2D152B",
                placeholder_grad_end="#160A14",
                divider="#3C1C38",
                border_card="#4A2245",
                border_surface="#3D1D39",
                border_surface_hover="#6B3264",
                border_input="#52264D",
                border_elevated="#5D2B57",
                border_elevated_hover="#803B78",
                border_disabled="#3C1C38",
                border_troubleshoot="#562851",
                border_tab_active="#76366F",
                border_checkbox="#662F60",
                text_primary="#FDF4FF",
                text_body="#F4D3F7",
                text_secondary="#CF96D4",
                text_muted="#AF75B5",
                text_checkbox="#E5B7EA",
                text_disabled="#85578A",
                text_on_accent="#FFFFFF",
                accent="#A21CAF",
                accent_hover="#C026D3",
                accent_pressed="#86198F",
                accent_bright="#E879F9",
                accent_bright_hover="#F0ABFC",
                accent_disabled_bg="#361C34",
                accent_disabled_fg="#997397",
                brand_grad_start="#86198F",
                brand_grad_end="#D946EF",
                brand_border="#E879F9",
                accent_soft_bg="#421445",
                accent_soft_bg_hover="#571B5B",
                accent_soft_fg="#F0ABFC",
                accent_soft_border="#D946EF",
                header_chip_active_fg="#F5D0FE",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#3F2A08",
                warning_fg="#FCD34D",
                warning_border="#B45309",
                danger_bg="#450A18",
                danger_fg="#FDA4AF",
                danger_border="#E11D48",
                neutral_pill_bg="#341831",
                neutral_pill_fg="#E5B7EA",
                neutral_pill_border="#683363",
            ),
            light=ThemePalette(
                theme_id="rosewood",
                name="Rosewood",
                mode="light",
                bg_window="#FCF3FB",
                bg_card="#FFFFFF",
                bg_surface="#FDF7FC",
                bg_surface_hover="#F8E9F6",
                bg_toolbar="#FAEEF9",
                bg_input="#FFFFFF",
                bg_elevated="#F5E0F3",
                bg_elevated_hover="#EECFEC",
                bg_active="#F2D8F0",
                bg_troubleshoot="#FAEEF9",
                bg_video="#160A14",
                placeholder_grad_start="#F5E0F3",
                placeholder_grad_end="#ECCCE9",
                divider="#EDD4EB",
                border_card="#E4C1E2",
                border_surface="#EACFE8",
                border_surface_hover="#D484CE",
                border_input="#DDB4DA",
                border_elevated="#DDB4DA",
                border_elevated_hover="#C972C3",
                border_disabled="#EDD4EB",
                border_troubleshoot="#E3B8E0",
                border_tab_active="#BF60B8",
                border_checkbox="#CE8AC9",
                text_primary="#320E30",
                text_body="#51214E",
                text_secondary="#7D437A",
                text_muted="#975B94",
                text_checkbox="#5E295B",
                text_disabled="#B58DB3",
                text_on_accent="#FFFFFF",
                accent="#A21CAF",
                accent_hover="#C026D3",
                accent_pressed="#86198F",
                accent_bright="#C026D3",
                accent_bright_hover="#D946EF",
                accent_disabled_bg="#EDD8EB",
                accent_disabled_fg="#A37DA0",
                brand_grad_start="#86198F",
                brand_grad_end="#C026D3",
                brand_border="#A21CAF",
                accent_soft_bg="#FAE8FF",
                accent_soft_bg_hover="#F5D0FE",
                accent_soft_fg="#701A75",
                accent_soft_border="#E879F9",
                header_chip_active_fg="#701A75",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#F59E0B",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#FB7185",
                neutral_pill_bg="#F5E0F3",
                neutral_pill_fg="#51214E",
                neutral_pill_border="#D8A6D4",
            ),
        ),
        ThemeDefinition(
            theme_id="slate",
            name="Slate",
            description="Minimalist graphite dark and clean alabaster light",
            dark=ThemePalette(
                theme_id="slate",
                name="Slate",
                mode="dark",
                bg_window="#0C0E12",
                bg_card="#15181F",
                bg_surface="#11141A",
                bg_surface_hover="#1A1F28",
                bg_toolbar="#101318",
                bg_input="#0E1015",
                bg_elevated="#1F2530",
                bg_elevated_hover="#2A3240",
                bg_active="#252C38",
                bg_troubleshoot="#181C24",
                bg_video="#060709",
                placeholder_grad_start="#1B2029",
                placeholder_grad_end="#0C0E12",
                divider="#232936",
                border_card="#2B3242",
                border_surface="#242B38",
                border_surface_hover="#3E495E",
                border_input="#303849",
                border_elevated="#364053",
                border_elevated_hover="#4B5973",
                border_disabled="#232936",
                border_troubleshoot="#323B4D",
                border_tab_active="#445169",
                border_checkbox="#3D485C",
                text_primary="#F8FAFC",
                text_body="#E2E8F0",
                text_secondary="#A3B1C6",
                text_muted="#8290A6",
                text_checkbox="#CBD5E1",
                text_disabled="#626E82",
                text_on_accent="#FFFFFF",
                accent="#475569",
                accent_hover="#64748B",
                accent_pressed="#334155",
                accent_bright="#94A3B8",
                accent_bright_hover="#CBD5E1",
                accent_disabled_bg="#20252E",
                accent_disabled_fg="#768194",
                brand_grad_start="#334155",
                brand_grad_end="#64748B",
                brand_border="#94A3B8",
                accent_soft_bg="#242B38",
                accent_soft_bg_hover="#303A4A",
                accent_soft_fg="#E2E8F0",
                accent_soft_border="#64748B",
                header_chip_active_fg="#F1F5F9",
                success_bg="#064E3B",
                success_hover_bg="#065F46",
                success_fg="#6EE7B7",
                success_border="#10B981",
                warning_bg="#3F2A08",
                warning_fg="#FCD34D",
                warning_border="#B45309",
                danger_bg="#450A18",
                danger_fg="#FDA4AF",
                danger_border="#E11D48",
                neutral_pill_bg="#1F2530",
                neutral_pill_fg="#CBD5E1",
                neutral_pill_border="#414D63",
            ),
            light=ThemePalette(
                theme_id="slate",
                name="Slate",
                mode="light",
                bg_window="#F4F5F7",
                bg_card="#FFFFFF",
                bg_surface="#F8F9FB",
                bg_surface_hover="#ECEFF4",
                bg_toolbar="#F0F2F5",
                bg_input="#FFFFFF",
                bg_elevated="#E5E9F0",
                bg_elevated_hover="#D6DCE6",
                bg_active="#DCE2EC",
                bg_troubleshoot="#F0F2F5",
                bg_video="#0C0E12",
                placeholder_grad_start="#E5E9F0",
                placeholder_grad_end="#D5DCE6",
                divider="#DCE1E9",
                border_card="#CED5E0",
                border_surface="#D6DCE6",
                border_surface_hover="#8B97AB",
                border_input="#C2CAD8",
                border_elevated="#C2CAD8",
                border_elevated_hover="#7B889E",
                border_disabled="#DCE1E9",
                border_troubleshoot="#C5CEDB",
                border_tab_active="#69778E",
                border_checkbox="#8F9BB0",
                text_primary="#0F172A",
                text_body="#1E293B",
                text_secondary="#475569",
                text_muted="#64748B",
                text_checkbox="#334155",
                text_disabled="#94A3B8",
                text_on_accent="#FFFFFF",
                accent="#334155",
                accent_hover="#475569",
                accent_pressed="#1E293B",
                accent_bright="#475569",
                accent_bright_hover="#64748B",
                accent_disabled_bg="#DCE1E9",
                accent_disabled_fg="#828E9E",
                brand_grad_start="#1E293B",
                brand_grad_end="#475569",
                brand_border="#334155",
                accent_soft_bg="#E2E8F0",
                accent_soft_bg_hover="#CBD5E1",
                accent_soft_fg="#1E293B",
                accent_soft_border="#94A3B8",
                header_chip_active_fg="#1E293B",
                success_bg="#DCFCE7",
                success_hover_bg="#BBF7D0",
                success_fg="#14532D",
                success_border="#22C55E",
                warning_bg="#FEF3C7",
                warning_fg="#92400E",
                warning_border="#F59E0B",
                danger_bg="#FFE4E6",
                danger_fg="#9F1239",
                danger_border="#FB7185",
                neutral_pill_bg="#E5E9F0",
                neutral_pill_fg="#1E293B",
                neutral_pill_border="#B2BCCB",
            ),
        ),
    )


THEME_PACK: tuple[ThemeDefinition, ...] = _build_theme_pack()
THEMES_BY_ID: dict[str, ThemeDefinition] = {theme.theme_id: theme for theme in THEME_PACK}

_ACTIVE_PALETTE: ThemePalette = THEMES_BY_ID[DEFAULT_THEME_ID].for_mode(DEFAULT_THEME_MODE)


def list_themes() -> tuple[ThemeDefinition, ...]:
    """Return all available theme definitions in display order."""
    return THEME_PACK


def normalize_theme_selection(
    theme_id: str | None,
    mode: str | None,
) -> tuple[str, str]:
    """Normalize a (theme_id, mode) pair, falling back safely to defaults."""
    clean_id = (
        theme_id.strip().lower()
        if isinstance(theme_id, str)
        else DEFAULT_THEME_ID
    )
    if clean_id not in THEMES_BY_ID:
        clean_id = DEFAULT_THEME_ID

    clean_mode = (
        mode.strip().lower()
        if isinstance(mode, str)
        else DEFAULT_THEME_MODE
    )
    if clean_mode not in VALID_THEME_MODES:
        clean_mode = DEFAULT_THEME_MODE

    return clean_id, clean_mode


def get_theme_palette(
    theme_id: str = DEFAULT_THEME_ID,
    mode: str = DEFAULT_THEME_MODE,
) -> ThemePalette:
    """Resolve a ThemePalette for the given theme_id and mode."""
    clean_id, clean_mode = normalize_theme_selection(theme_id, mode)
    return THEMES_BY_ID[clean_id].for_mode(clean_mode)


def get_active_palette() -> ThemePalette:
    """Return the currently active global ThemePalette for custom-painted widgets."""
    return _ACTIVE_PALETTE


def set_active_palette(palette: ThemePalette) -> None:
    """Update the active global ThemePalette used by custom-painted widgets."""
    global _ACTIVE_PALETTE
    _ACTIVE_PALETTE = palette


def status_pill_styles(palette: ThemePalette) -> dict[str, tuple[str, str, str]]:
    """Return status pill (bg, fg, border) color tuples for the given ThemePalette."""
    return {
        "Ready": (palette.bg_elevated, palette.text_secondary, palette.border_elevated),
        "Scanning": (palette.accent_soft_bg, palette.accent_soft_fg, palette.accent_soft_border),
        ExtractionStatus.SUCCESS.value: (
            palette.success_bg,
            palette.success_fg,
            palette.success_border,
        ),
        ExtractionStatus.PARTIAL_STREAM_ONLY.value: (
            palette.warning_bg,
            palette.warning_fg,
            palette.warning_border,
        ),
        ExtractionStatus.FAILED_DRM_PROTECTED.value: (
            palette.danger_bg,
            palette.danger_fg,
            palette.danger_border,
        ),
        ExtractionStatus.NO_VIDEO_FOUND.value: (
            palette.neutral_pill_bg,
            palette.neutral_pill_fg,
            palette.neutral_pill_border,
        ),
    }


def build_fullscreen_fallback_stylesheet(palette: ThemePalette) -> str:
    """Build the compact stylesheet used when MediaPlayerWidget enters standalone fullscreen."""
    return f"""
QWidget#fullscreenHost, QWidget#playerSurface {{
    background-color: {palette.bg_window};
    color: {palette.text_primary};
}}
QFrame#videoFrame {{
    background-color: {palette.bg_video};
    border: 1px solid {palette.border_card};
    border-radius: 10px;
}}
QFrame#playerControlsBar {{
    background-color: {palette.bg_surface};
    border: 1px solid {palette.border_surface};
    border-radius: 10px;
}}
QPushButton#playerPrimaryBtn {{
    background-color: {palette.accent};
    color: {palette.text_on_accent};
    border: none;
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#playerBtn, QPushButton#playerToggleBtn, QPushButton#playerFsBtn {{
    background-color: {palette.bg_elevated};
    color: {palette.text_body};
    border: 1px solid {palette.border_elevated};
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 600;
}}
QLabel#timeLabel {{
    color: {palette.text_secondary};
    font-size: 11px;
}}
"""


def build_stylesheet(palette: ThemePalette) -> str:
    """Build the complete PyQt6 application stylesheet for the given ThemePalette."""
    p = palette
    return f"""
QMainWindow, QWidget#centralRoot, QWidget#fullscreenHost {{
    background-color: {p.bg_window};
    color: {p.text_primary};
    font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;
}}
QWidget#playerSurface {{
    background-color: transparent;
}}
QFrame#divider {{
    background-color: {p.divider};
    border: none;
}}
QFrame#card {{
    background-color: {p.bg_card};
    border: 1px solid {p.border_card};
    border-radius: 14px;
}}
QFrame#sourceCard {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_surface};
    border-radius: 10px;
}}
QFrame#sourceCard:hover {{
    border-color: {p.border_surface_hover};
}}
QFrame#troubleshootCard {{
    background-color: {p.bg_troubleshoot};
    border: 1px solid {p.border_troubleshoot};
    border-radius: 10px;
}}
QFrame#videoFrame {{
    background-color: {p.bg_video};
    border: 1px solid {p.border_card};
    border-radius: 10px;
}}
QWidget#videoPlaceholder {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p.placeholder_grad_start}, stop:1 {p.placeholder_grad_end});
    color: {p.text_muted};
    border-radius: 8px;
}}
QFrame#playerControlsBar {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_surface};
    border-radius: 10px;
}}
QLabel#brandTitle {{
    color: {p.text_primary};
    font-size: 14px;
    font-weight: 700;
}}
QLabel#brandSubtitle {{
    color: {p.text_secondary};
    font-size: 11px;
}}
QLabel#appTitle {{
    color: {p.text_primary};
    font-size: 20px;
    font-weight: 700;
}}
QLabel#appSubtitle {{
    color: {p.text_secondary};
    font-size: 12px;
}}
QLabel#eyebrow {{
    color: {p.text_muted};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
}}
QLabel#previewTitle {{
    color: {p.text_primary};
    font-size: 14px;
    font-weight: 600;
}}
QLabel#previewSummary {{
    color: {p.text_secondary};
    font-size: 12px;
}}
QLabel#previewMeta {{
    color: {p.text_muted};
    font-size: 11px;
}}
QLabel#emptyState {{
    color: {p.text_muted};
    font-size: 13px;
}}
QLabel#timeLabel {{
    color: {p.text_secondary};
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 11px;
}}
QLabel#playerInfo {{
    color: {p.text_muted};
    font-size: 11px;
}}
QLabel#playerStateBadge {{
    background-color: {p.bg_elevated};
    color: {p.text_secondary};
    border: 1px solid {p.border_elevated};
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#activeThemeBadge {{
    background-color: {p.accent_soft_bg};
    color: {p.accent_soft_fg};
    border: 1px solid {p.accent_soft_border};
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#libraryCardTitle, QLabel#troubleshootTitle {{
    color: {p.text_primary};
    font-size: 12px;
    font-weight: 700;
}}
QLabel#libraryCardMeta {{
    color: {p.text_secondary};
    font-size: 10px;
}}
QLabel#troubleshootText {{
    color: {p.text_secondary};
    font-size: 11px;
}}
QLabel#troubleshootDanger {{
    color: {p.danger_fg};
    font-size: 11px;
}}
QLabel#chipStream {{
    background-color: {p.warning_bg};
    color: {p.warning_fg};
    border: 1px solid {p.warning_border};
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#chipDirect {{
    background-color: {p.success_bg};
    color: {p.success_fg};
    border: 1px solid {p.success_border};
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#chipNeutral {{
    background-color: {p.bg_elevated};
    color: {p.text_body};
    border: 1px solid {p.border_elevated};
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#chipHeaderNone {{
    background-color: {p.bg_input};
    color: {p.text_secondary};
    border: 1px solid {p.border_surface};
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#chipHeaderReq {{
    background-color: {p.accent_soft_bg};
    color: {p.header_chip_active_fg};
    border: 1px solid {p.accent_soft_border};
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QLineEdit#urlInput {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_input};
    border-radius: 10px;
    padding: 10px 14px;
    font-size: 13px;
    selection-background-color: {p.accent};
}}
QLineEdit#urlInput:focus {{
    border: 1px solid {p.accent_bright};
}}
QLineEdit#sourceUrlLine {{
    background-color: {p.bg_input};
    color: {p.text_body};
    border: 1px solid {p.border_input};
    border-radius: 7px;
    padding: 6px 10px;
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 11px;
    selection-background-color: {p.accent};
}}
QComboBox#playerSourceCombo {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_input};
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
}}
QComboBox#playerSourceCombo:focus {{
    border: 1px solid {p.accent_bright};
}}
QComboBox#playerSourceCombo:disabled {{
    color: {p.text_disabled};
    border-color: {p.border_disabled};
}}
QComboBox#playerSourceCombo QAbstractItemView {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_input};
    selection-background-color: {p.accent};
    selection-color: {p.text_on_accent};
}}
QPushButton#primaryBtn, QPushButton#playerPrimaryBtn {{
    background-color: {p.accent};
    color: {p.text_on_accent};
    border: none;
    border-radius: 10px;
    padding: 10px 20px;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton#playerPrimaryBtn {{
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
}}
QPushButton#primaryBtn:hover, QPushButton#playerPrimaryBtn:hover {{
    background-color: {p.accent_hover};
}}
QPushButton#primaryBtn:pressed, QPushButton#playerPrimaryBtn:pressed {{
    background-color: {p.accent_pressed};
}}
QPushButton#primaryBtn:disabled, QPushButton#playerPrimaryBtn:disabled {{
    background-color: {p.accent_disabled_bg};
    color: {p.accent_disabled_fg};
}}
QPushButton#secondaryBtn {{
    background-color: {p.bg_elevated};
    color: {p.text_body};
    border: 1px solid {p.border_elevated};
    border-radius: 10px;
    padding: 10px 16px;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton#secondaryBtn:hover {{
    background-color: {p.bg_elevated_hover};
    color: {p.text_primary};
}}
QPushButton#smallBtn, QPushButton#playerBtn, QPushButton#playerToggleBtn, QPushButton#playerFsBtn {{
    background-color: {p.bg_elevated};
    color: {p.text_body};
    border: 1px solid {p.border_elevated};
    border-radius: 7px;
    padding: 5px 11px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#playerBtn, QPushButton#playerToggleBtn, QPushButton#playerFsBtn {{
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12px;
}}
QPushButton#smallBtn:hover, QPushButton#playerBtn:hover, QPushButton#playerToggleBtn:hover, QPushButton#playerFsBtn:hover {{
    background-color: {p.bg_elevated_hover};
    border-color: {p.border_elevated_hover};
    color: {p.text_primary};
}}
QPushButton#smallBtn:disabled, QPushButton#playerBtn:disabled, QPushButton#playerToggleBtn:disabled, QPushButton#playerFsBtn:disabled {{
    color: {p.text_disabled};
    border-color: {p.border_disabled};
}}
QPushButton#playerToggleBtn:checked {{
    background-color: {p.danger_bg};
    color: {p.danger_fg};
    border: 1px solid {p.danger_border};
}}
QPushButton#playerFsBtn:checked {{
    background-color: {p.bg_active};
    color: {p.text_primary};
    border: 1px solid {p.accent_bright};
}}
QPushButton#smallPrimaryBtn {{
    background-color: {p.accent};
    color: {p.text_on_accent};
    border: 1px solid {p.accent_hover};
    border-radius: 7px;
    padding: 5px 11px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#smallPrimaryBtn:hover {{
    background-color: {p.accent_hover};
}}
QPushButton#smallPrimaryBtn:pressed {{
    background-color: {p.accent_pressed};
}}
QPushButton#modeToggleBtn {{
    background-color: {p.bg_elevated};
    color: {p.text_secondary};
    border: 1px solid {p.border_elevated};
    border-radius: 8px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#modeToggleBtn:hover {{
    background-color: {p.bg_elevated_hover};
    border-color: {p.border_elevated_hover};
    color: {p.text_primary};
}}
QPushButton#modeToggleBtn:checked {{
    background-color: {p.accent};
    color: {p.text_on_accent};
    border: 1px solid {p.accent_bright};
}}
QPushButton#tabBtn {{
    background-color: transparent;
    color: {p.text_muted};
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#tabBtn:hover {{
    color: {p.text_primary};
    background-color: {p.bg_elevated};
}}
QPushButton#tabBtn:checked {{
    background-color: {p.bg_active};
    color: {p.text_primary};
    border: 1px solid {p.border_tab_active};
}}
QSlider#seekSlider::groove:horizontal, QSlider#volumeSlider::groove:horizontal {{
    background: {p.border_surface};
    height: 6px;
    border-radius: 3px;
}}
QSlider#seekSlider::sub-page:horizontal, QSlider#volumeSlider::sub-page:horizontal {{
    background: {p.accent_hover};
    border-radius: 3px;
}}
QSlider#seekSlider::handle:horizontal, QSlider#volumeSlider::handle:horizontal {{
    background: {p.accent_bright};
    border: 1px solid {p.accent};
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}}
QSlider#seekSlider::handle:horizontal:hover, QSlider#volumeSlider::handle:horizontal:hover {{
    background: {p.accent_bright_hover};
}}
QProgressBar#scanProgress {{
    background-color: {p.bg_elevated};
    border: none;
    border-radius: 2px;
}}
QProgressBar#scanProgress::chunk {{
    background-color: {p.accent_bright};
    border-radius: 2px;
}}
QScrollArea#sourcesScroll, QScrollArea#libraryScroll, QScrollArea#settingsScroll {{
    background-color: transparent;
    border: none;
}}
QWidget#sourcesContainer, QWidget#libraryContainer, QWidget#settingsContainer {{
    background-color: transparent;
}}
QFrame#sidebar {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_surface};
    border-radius: 14px;
}}
QPushButton#navBtn {{
    background-color: transparent;
    color: {p.text_secondary};
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 10px 14px;
    text-align: left;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton#navBtn:hover {{
    background-color: {p.bg_elevated};
    color: {p.text_primary};
}}
QPushButton#navBtn:checked {{
    background-color: {p.bg_active};
    color: {p.text_primary};
    border: 1px solid {p.accent_bright};
}}
QPushButton#nowPlayingBtn {{
    background-color: {p.accent_soft_bg};
    color: {p.accent_soft_fg};
    border: 1px solid {p.accent_soft_border};
    border-radius: 9px;
    padding: 9px 12px;
    text-align: left;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#nowPlayingBtn:hover {{
    background-color: {p.accent_soft_bg_hover};
    color: {p.text_primary};
}}
QSpinBox#settingsSpin {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_input};
    border-radius: 8px;
    padding: 5px 8px;
    font-size: 12px;
    font-weight: 600;
    min-width: 58px;
}}
QSpinBox#settingsSpin:focus {{
    border: 1px solid {p.accent_bright};
}}
QPushButton#stepperBtn {{
    background-color: {p.bg_elevated};
    color: {p.text_primary};
    border: 1px solid {p.border_elevated};
    border-radius: 7px;
    font-size: 14px;
    font-weight: 700;
    min-width: 28px;
    max-width: 28px;
    min-height: 28px;
    max-height: 28px;
    padding: 0px;
}}
QPushButton#stepperBtn:hover {{
    background-color: {p.bg_elevated_hover};
    border-color: {p.accent_bright};
}}
QFrame#libraryToolbar {{
    background-color: {p.bg_toolbar};
    border: 1px solid {p.border_disabled};
    border-radius: 10px;
}}
QLabel#libraryCountPill {{
    background-color: {p.bg_elevated};
    color: {p.text_secondary};
    border: 1px solid {p.border_surface};
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#watchedActiveBtn {{
    background-color: {p.success_bg};
    color: {p.success_fg};
    border: 1px solid {p.success_border};
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#watchedActiveBtn:hover {{
    background-color: {p.success_hover_bg};
    color: {p.text_primary};
}}
QFrame#libraryCard, QFrame#libraryGroupCard {{
    background-color: {p.bg_surface};
    border: 1px solid {p.border_surface};
    border-radius: 10px;
}}
QFrame#libraryCard:hover, QFrame#libraryGroupCard:hover {{
    background-color: {p.bg_surface_hover};
    border: 1px solid {p.accent_bright};
}}
QLabel#librarySectionTitle {{
    color: {p.text_muted};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
}}
QLineEdit#librarySearch {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_input};
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
    selection-background-color: {p.accent};
}}
QLineEdit#librarySearch:focus {{
    border: 1px solid {p.accent_bright};
}}
QComboBox#libraryCombo {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_input};
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11px;
}}
QComboBox#libraryCombo:hover {{
    border-color: {p.border_tab_active};
}}
QComboBox#libraryCombo:focus {{
    border: 1px solid {p.accent_bright};
}}
QComboBox#libraryCombo QAbstractItemView {{
    background-color: {p.bg_input};
    color: {p.text_primary};
    border: 1px solid {p.border_input};
    selection-background-color: {p.accent};
    selection-color: {p.text_on_accent};
}}
QPlainTextEdit#reportView {{
    background-color: {p.bg_input};
    color: {p.text_body};
    border: 1px solid {p.border_input};
    border-radius: 10px;
    padding: 12px;
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 12px;
    selection-background-color: {p.accent};
}}
QMenu {{
    background-color: {p.bg_card};
    color: {p.text_primary};
    border: 1px solid {p.border_card};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 14px;
    border-radius: 5px;
}}
QMenu::item:selected {{
    background-color: {p.accent};
    color: {p.text_on_accent};
}}
QToolTip {{
    background-color: {p.bg_card};
    color: {p.text_primary};
    border: 1px solid {p.border_card};
    padding: 4px 8px;
    border-radius: 6px;
}}
QScrollBar:vertical {{
    background: {p.bg_window};
    width: 8px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical {{
    background: {p.border_elevated};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background: {p.bg_window};
    height: 8px;
    border-radius: 4px;
}}
QScrollBar::handle:horizontal {{
    background: {p.border_elevated};
    border-radius: 4px;
    min-width: 24px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
"""
