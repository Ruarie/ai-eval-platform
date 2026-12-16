import type { GlobalThemeOverrides } from 'naive-ui'

// Naive UI 主题覆盖：严格对齐 DESIGN.md（P3 素纸暖岩 + C1 液态胶囊柔圆）
// 明暗两套令牌成对维护，并与 styles/tokens.css 保持完全一致。
const fontFamily =
  '"Segoe UI Variable Text", "Segoe UI", "PingFang SC", "Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans CJK SC", system-ui, sans-serif'
const fontFamilyMono =
  '"Cascadia Mono", "JetBrains Mono", "Sarasa Mono SC", "Microsoft YaHei UI", ui-monospace, monospace'

const typography: GlobalThemeOverrides['common'] = {
  fontFamily,
  fontFamilyMono,
  fontSize: 'var(--font-size-base)',
  fontSizeMini: 'var(--font-size-sm)',
  fontSizeTiny: 'var(--font-size-sm)',
  fontSizeSmall: 'var(--font-size-md)',
  fontSizeMedium: 'var(--font-size-base)',
  fontSizeLarge: 'var(--font-size-lg)',
  fontSizeHuge: 'var(--font-size-xl)',
  borderRadius: '12px',
  borderRadiusSmall: '8px',
}

const pillShape: Partial<GlobalThemeOverrides> = {
  Button: {
    borderRadiusTiny: '999px',
    borderRadiusSmall: '999px',
    borderRadiusMedium: '999px',
    borderRadiusLarge: '999px',
  },
  Tag: {
    borderRadius: '999px',
  },
  Input: {
    borderRadius: '12px',
  },
  Card: {
    borderRadius: '16px',
  },
}

export const themeOverrides: GlobalThemeOverrides = {
  ...pillShape,
  common: {
    ...typography,
    primaryColor: '#485e56',
    primaryColorHover: '#384c45',
    primaryColorPressed: '#2c3d37',
    primaryColorSuppl: '#e5efea',
    successColor: '#2a634c',
    warningColor: '#925318',
    errorColor: '#a63333',
    infoColor: '#3b5f7a',
    bodyColor: '#f6f4f0',
    cardColor: '#fcfbf8',
    modalColor: '#fcfbf8',
    popoverColor: '#fcfbf8',
    tableColor: '#fcfbf8',
    tableHeaderColor: '#ede9e1',
    inputColor: '#fcfbf8',
    borderColor: 'rgba(31, 29, 26, 0.12)',
    dividerColor: 'rgba(31, 29, 26, 0.09)',
    textColorBase: '#1f1d1a',
    textColor1: '#1f1d1a',
    textColor2: '#5c574f',
    textColor3: '#6e685f',
    placeholderColor: '#6e685f',
    hoverColor: 'rgba(31, 29, 26, 0.04)',
  },
  Button: {
    ...pillShape.Button,
    colorPrimary: '#25221e',
    colorHoverPrimary: '#38332d',
    colorPressedPrimary: '#1a1815',
    colorFocusPrimary: '#38332d',
    colorDisabledPrimary: '#25221e',
    borderPrimary: '1px solid #25221e',
    borderHoverPrimary: '1px solid #38332d',
    borderPressedPrimary: '1px solid #1a1815',
    borderFocusPrimary: '1px solid #38332d',
    borderDisabledPrimary: '1px solid #25221e',
    textColorPrimary: '#fcfbf8',
    textColorHoverPrimary: '#fcfbf8',
    textColorPressedPrimary: '#fcfbf8',
    textColorFocusPrimary: '#fcfbf8',
    textColorDisabledPrimary: '#fcfbf8',
  },
}

/** 深色覆盖：色值与 styles/tokens.css 的 [data-theme='dark'] 完全对齐。 */
export const darkThemeOverrides: GlobalThemeOverrides = {
  ...pillShape,
  common: {
    ...typography,
    primaryColor: '#8eb3a5',
    primaryColorHover: '#a2c4b7',
    primaryColorPressed: '#789e90',
    primaryColorSuppl: '#365249',
    successColor: '#74c2a2',
    warningColor: '#e5b263',
    errorColor: '#f08a8a',
    infoColor: '#88b3d4',
    bodyColor: '#131210',
    cardColor: '#1b1917',
    modalColor: '#1b1917',
    popoverColor: '#1f1d1a',
    tableColor: '#1b1917',
    tableHeaderColor: '#26231f',
    inputColor: '#1b1917',
    borderColor: 'rgba(255, 250, 240, 0.12)',
    dividerColor: 'rgba(255, 250, 240, 0.09)',
    textColorBase: '#f3f1ed',
    textColor1: '#f3f1ed',
    textColor2: '#b5afa6',
    textColor3: '#9b948b',
    placeholderColor: '#9b948b',
    hoverColor: 'rgba(255, 250, 240, 0.05)',
  },
  Button: {
    ...pillShape.Button,
    colorPrimary: '#f1eee8',
    colorHoverPrimary: '#ffffff',
    colorPressedPrimary: '#ddd8ce',
    colorFocusPrimary: '#ffffff',
    colorDisabledPrimary: '#f1eee8',
    borderPrimary: '1px solid #f1eee8',
    borderHoverPrimary: '1px solid #ffffff',
    borderPressedPrimary: '1px solid #ddd8ce',
    borderFocusPrimary: '1px solid #ffffff',
    borderDisabledPrimary: '1px solid #f1eee8',
    textColorPrimary: '#1b1917',
    textColorHoverPrimary: '#1b1917',
    textColorPressedPrimary: '#1b1917',
    textColorFocusPrimary: '#1b1917',
    textColorDisabledPrimary: '#1b1917',
  },
}
