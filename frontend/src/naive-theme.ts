import type { GlobalThemeOverrides } from 'naive-ui'

// Naive UI 主题覆盖：对齐工作台的薄荷绿与深空蓝令牌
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
  borderRadius: '8px',
  borderRadiusSmall: '8px',
}

const controlShape: Partial<GlobalThemeOverrides> = {
  Button: {
    borderRadiusTiny: '8px',
    borderRadiusSmall: '8px',
    borderRadiusMedium: '8px',
    borderRadiusLarge: '8px',
  },
  Tag: {
    borderRadius: '999px',
  },
  Card: {
    borderRadius: '12px',
  },
}

export const themeOverrides: GlobalThemeOverrides = {
  ...controlShape,
  Input: { borderRadius: '8px', border: '1px solid #c3cfd9' },
  Select: { peers: { InternalSelection: { border: '1px solid #c3cfd9' } } },
  common: {
    ...typography,
    primaryColor: '#086950',
    primaryColorHover: '#055a45',
    primaryColorPressed: '#064a39',
    primaryColorSuppl: '#d6f6eb',
    successColor: '#0b6a4c',
    warningColor: '#93500d',
    errorColor: '#ba303e',
    infoColor: '#275d9a',
    bodyColor: '#f4f8fa',
    cardColor: '#ffffff',
    modalColor: '#ffffff',
    popoverColor: '#ffffff',
    tableColor: '#ffffff',
    tableHeaderColor: '#eef4f6',
    inputColor: '#ffffff',
    borderColor: 'rgba(21, 35, 56, 0.12)',
    dividerColor: 'rgba(21, 35, 56, 0.09)',
    textColorBase: '#152338',
    textColor1: '#152338',
    textColor2: '#42566c',
    textColor3: '#596d80',
    placeholderColor: '#596d80',
    hoverColor: 'rgba(21, 35, 56, 0.04)',
  },
  Button: {
    ...controlShape.Button,
    colorPrimary: '#08755e',
    colorHoverPrimary: '#065e4c',
    colorPressedPrimary: '#054d40',
    colorFocusPrimary: '#065e4c',
    colorDisabledPrimary: '#08755e',
    borderPrimary: '1px solid #08755e',
    borderHoverPrimary: '1px solid #065e4c',
    borderPressedPrimary: '1px solid #054d40',
    borderFocusPrimary: '1px solid #065e4c',
    borderDisabledPrimary: '1px solid #08755e',
    textColorPrimary: '#ffffff',
    textColorHoverPrimary: '#ffffff',
    textColorPressedPrimary: '#ffffff',
    textColorFocusPrimary: '#ffffff',
    textColorDisabledPrimary: '#ffffff',
  },
}

/** 深色覆盖：色值与 styles/tokens.css 的 [data-theme='dark'] 完全对齐。 */
export const darkThemeOverrides: GlobalThemeOverrides = {
  ...controlShape,
  // 深色组件默认使用透明边框。显式划出表单控件，聚焦和校验提示仍走各自状态色。
  Input: { borderRadius: '8px', border: '1px solid #526981' },
  Select: { peers: { InternalSelection: { border: '1px solid #526981' } } },
  common: {
    ...typography,
    primaryColor: '#62e3bf',
    primaryColorHover: '#89edd1',
    primaryColorPressed: '#4dcba9',
    primaryColorSuppl: '#076451',
    successColor: '#6ce1b0',
    warningColor: '#ffbf73',
    errorColor: '#ff939f',
    infoColor: '#91c5ff',
    bodyColor: '#0c1422',
    cardColor: '#131f31',
    modalColor: '#131f31',
    popoverColor: '#131f31',
    tableColor: '#131f31',
    tableHeaderColor: '#1d2c40',
    inputColor: '#0c1422',
    borderColor: 'rgba(192, 216, 247, 0.12)',
    dividerColor: 'rgba(192, 216, 247, 0.09)',
    textColorBase: '#eef5ff',
    textColor1: '#eef5ff',
    textColor2: '#c0cee2',
    textColor3: '#a0b3ca',
    placeholderColor: '#a0b3ca',
    hoverColor: 'rgba(192, 216, 247, 0.05)',
  },
  Button: {
    ...controlShape.Button,
    colorPrimary: '#62e3bf',
    colorHoverPrimary: '#89edd1',
    colorPressedPrimary: '#4dcba9',
    colorFocusPrimary: '#89edd1',
    colorDisabledPrimary: '#62e3bf',
    borderPrimary: '1px solid #62e3bf',
    borderHoverPrimary: '1px solid #89edd1',
    borderPressedPrimary: '1px solid #4dcba9',
    borderFocusPrimary: '1px solid #89edd1',
    borderDisabledPrimary: '1px solid #62e3bf',
    textColorPrimary: '#092d29',
    textColorHoverPrimary: '#092d29',
    textColorPressedPrimary: '#092d29',
    textColorFocusPrimary: '#092d29',
    textColorDisabledPrimary: '#092d29',
  },
}
