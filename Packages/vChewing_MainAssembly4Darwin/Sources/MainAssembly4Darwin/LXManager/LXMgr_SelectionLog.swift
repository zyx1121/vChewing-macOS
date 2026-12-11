// (c) 2022 and onwards The vChewing Project (MulanPSL-2.0 License).
// ====================
// This code is released under the SPDX-License-Identifier: `MulanPSL-2.0`.

import Carbon
import Foundation

extension LXMgr {
  /// 本機選字記錄之檔案路徑。
  ///
  /// 與漸退記憶資料同處於預設使用者資料目錄之上層，不隨使用者指定的辭典目錄
  /// （可能位於 iCloud）而改變。
  public static func selectionLogURL() -> URL {
    URL(fileURLWithPath: dataFolderPath(isDefaultFolder: true))
      .deletingLastPathComponent()
      .appendingPathComponent("vChewing_selection-log.jsonl")
  }

  /// 目前是否有任何行程啟用了安全輸入（例如游標位於密碼欄）。
  public static func isSecureEventInputEnabled() -> Bool {
    IsSecureEventInputEnabled()
  }
}
