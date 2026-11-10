// T-067: a panel tab with no control inside it. The library's own close control sat inside the tab (a button inside a
// tab: axe nested-interactive; keyboard users could not reach it anyway). Closing is offered in each panel group's header
// instead (the terminal's HeadActions, the Advanced workspace's CloseActive).
import { DockviewDefaultTab, type IDockviewPanelHeaderProps } from "dockview-react";

export function PanelTab(props: IDockviewPanelHeaderProps) {
  return <DockviewDefaultTab {...props} hideClose />;
}
