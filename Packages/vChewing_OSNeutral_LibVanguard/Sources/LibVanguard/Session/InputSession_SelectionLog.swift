// (c) 2022 and onwards The vChewing Project (LGPL v3.0 License or later).
// ====================
// This code is released under the SPDX-License-Identifier: `LGPL-3.0-or-later`.

import Foundation

// MARK: - SelectionLog

/// 本機選字記錄：每次於選字窗顯式選字時，追加一行 JSON 至記錄檔。
///
/// - 只記錄「讀音、所選候選字、其排序、候選總數、時間、輸入模式」，不記錄整句或客體 App。
/// - 安全輸入（密碼欄）狀態下一律不記錄；宿主未注入安全輸入判斷時亦不記錄。
/// - 資料只寫入本機檔案，不經任何網路。
public enum SelectionLog {
  public struct Record: Codable, Equatable {
    /// UNIX 時間戳（秒）。
    public var ts: Double
    /// 以「-」連接的讀音鍵陣列。
    public var reading: String
    /// 所選候選字。
    public var value: String
    /// 所選候選字在選字窗內的排序（0 起算；0 即首位候選）。
    public var rank: Int
    /// 選字窗內候選總數。
    public var total: Int
    /// 這次選字是否換掉了組字區原本的內容（選了原本就顯示的字則為 false）。
    public var changed: Bool?
    /// 輸入模式（`cht` 或 `chs`）。
    public var mode: String
  }

  /// 將一筆記錄追加至指定檔案。檔案不存在時建立之。
  public static func append(_ record: Record, to url: URL) {
    lock.lock()
    defer { lock.unlock() }
    guard var data = try? encoder.encode(record) else { return }
    data.append(0x0A)
    let fileManager = FileManager.default
    if !fileManager.fileExists(atPath: url.path) {
      try? fileManager.createDirectory(
        at: url.deletingLastPathComponent(), withIntermediateDirectories: true
      )
      fileManager.createFile(atPath: url.path, contents: data)
      return
    }
    guard let handle = try? FileHandle(forWritingTo: url) else { return }
    defer { handle.closeFile() }
    handle.seekToEndOfFile()
    handle.write(data)
  }

  private static let lock = NSLock()
  private static let encoder: JSONEncoder = {
    let result = JSONEncoder()
    result.outputFormatting = [.sortedKeys]
    return result
  }()
}

// MARK: - SessionProtocol + SelectionLog

/// 選字確認前先備妥之記錄；待組字器套用候選之後再補上 `changed` 並寫入。
public struct PendingSelectionLog {
  var record: SelectionLog.Record
  var url: URL
  var sentenceBefore: String
}

extension SessionProtocol {
  /// 於選字確認時、套用候選之前呼叫：若符合條件，則備妥一筆記錄。
  func makePendingSelectionLog(at index: Int) -> PendingSelectionLog? {
    guard prefs.logCandidateSelectionsLocally else { return nil }
    guard state.type == .ofCandidates, (0 ..< state.candidates.count).contains(index) else { return nil }
    guard !host.isSecureEventInputEnabled() else { return nil }
    guard let url = host.selectionLogURL(), let inputHandler else { return nil }
    let mode: String
    switch inputMode {
    case .imeModeCHT: mode = "cht"
    case .imeModeCHS: mode = "chs"
    case .imeModeNULL: return nil
    }
    let candidate = state.candidates[index]
    let record = SelectionLog.Record(
      ts: Date().timeIntervalSince1970,
      reading: candidate.keyArray.joined(separator: "-"),
      value: candidate.value,
      rank: index,
      total: state.candidates.count,
      changed: nil,
      mode: mode
    )
    let before = inputHandler.assembler.assembledSentence.values.joined()
    return PendingSelectionLog(record: record, url: url, sentenceBefore: before)
  }

  /// 於組字器套用候選之後呼叫：補上 `changed` 並寫入記錄檔。
  func commitSelectionLog(_ pending: PendingSelectionLog?) {
    guard var pending, let inputHandler else { return }
    let after = inputHandler.assembler.assembledSentence.values.joined()
    pending.record.changed = after != pending.sentenceBefore
    SelectionLog.append(pending.record, to: pending.url)
  }
}
