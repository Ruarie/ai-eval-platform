import type { GlobalThemeOverrides } from 'naive-ui'

// Naive UI 主题覆盖：对齐光学测试台的冷银液态玻璃与深钛黑令牌
// 明暗两套令牌成对维护，并与 styles/tokens.css 保持完全一致。
const fontFamily =
  '"Noto Sans SC", "Source Han Sans SC", "Noto Sans CJK SC", sans-serif'
const fontFamilyMono =
  '"Sarasa Mono SC", "Noto Sans Mono CJK SC", "Source Han Mono SC", ui-monospace, monospace'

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
  borderRadius: '10px',
  borderRadiusSmall: '8px',
}

const controlShape: Partial<GlobalThemeOverrides> = {
  Button: {
    borderRadiusTiny: '8px',
    borderRadiusSmall: '10px',
    borderRadiusMedium: '10px',
    borderRadiusLarge: '12px',
  },
  Tag: {
    borderRadius: '999px',
  },
  Card: {
    borderRadius: '16px',
  },
}

export const themeOverrides: GlobalThemeOverrides = {
  ...controlShape,
  Input: { borderRadius: '12px', border: '1px solid #c3cfd9' },
  Select: { peers: { InternalSelection: { border: '1px solid #c3cfd9' } } },
  common: {
    ...typography,
    primaryColor: '#0d6b46',
    primaryColorHover: '#095a3a',
    primaryColorPressed: '#074b31',
    primaryColorSuppl: '#d6f3ea',
    successColor: '#0b6a4c',
    warningColor: '#93500d',
    errorColor: '#ba303e',
    infoColor: '#275d9a',
    bodyColor: '#DCE3EC',
    cardColor: '#FAFCFE',
    modalColor: '#F8FAFD',
    popoverColor: '#FAFCFE',
    tableColor: '#FAFCFE',
    tableHeaderColor: '#E2EDF4',
    inputColor: '#FFFFFF',
    borderColor: 'rgba(17, 24, 28, 0.13)',
    dividerColor: 'rgba(17, 24, 28, 0.10)',
    textColorBase: '#11181C',
    textColor1: '#11181C',
    textColor2: '#3F4F58',
    textColor3: '#4E606B',
    placeholderColor: '#4E606B',
    hoverColor: 'rgba(21, 35, 56, 0.04)',
  },
  Button: {
    ...controlShape.Button,
    colorPrimary: '#0d6b46',
    colorHoverPrimary: '#095a3a',
    colorPressedPrimary: '#074b31',
    colorFocusPrimary: '#095a3a',
    colorDisabledPrimary: '#0d6b46',
    borderPrimary: '1px solid #0d6b46',
    borderHoverPrimary: '1px solid #095a3a',
    borderPressedPrimary: '1px solid #074b31',
    borderFocusPrimary: '1px solid #095a3a',
    borderDisabledPrimary: '1px solid #0d6b46',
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
  Input: { borderRadius: '12px', border: '1px solid #526981' },
  Select: { peers: { InternalSelection: { border: '1px solid #526981' } } },
  common: {
    ...typography,
    primaryColor: '#e2d4b7',
    primaryColorHover: '#efe4cd',
    primaryColorPressed: '#d2c09d',
    primaryColorSuppl: '#6e5d3f',
    successColor: '#6ce1b0',
    warningColor: '#ffbf73',
    errorColor: '#ff939f',
    infoColor: '#91c5ff',
    bodyColor: '#050608',
    cardColor: '#111319',
    modalColor: '#111319',
    popoverColor: '#111319',
    tableColor: '#111319',
    tableHeaderColor: '#181B22',
    inputColor: '#0A0C11',
    borderColor: 'rgba(255, 255, 255, 0.12)',
    dividerColor: 'rgba(255, 255, 255, 0.085)',
    textColorBase: '#F5F6F8',
    textColor1: '#F5F6F8',
    textColor2: '#A1A6B2',
    textColor3: '#7C8491',
    placeholderColor: '#7C8491',
    hoverColor: 'rgba(255, 255, 255, 0.05)',
  },
  Button: {
    ...controlShape.Button,
    colorPrimary: '#e2d4b7',
    colorHoverPrimary: '#efe4cd',
    colorPressedPrimary: '#d2c09d',
    colorFocusPrimary: '#efe4cd',
    colorDisabledPrimary: '#e2d4b7',
    borderPrimary: '1px solid #e2d4b7',
    borderHoverPrimary: '1px solid #efe4cd',
    borderPressedPrimary: '1px solid #d2c09d',
    borderFocusPrimary: '1px solid #efe4cd',
    borderDisabledPrimary: '1px solid #e2d4b7',
    textColorPrimary: '#090a0d',
    textColorHoverPrimary: '#090a0d',
    textColorPressedPrimary: '#090a0d',
    textColorFocusPrimary: '#090a0d',
    textColorDisabledPrimary: '#090a0d',
  },
}
