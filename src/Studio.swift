import AppKit
import WebKit

// No HTTP server, no remote pages and no browser profile. Only this window owns the bridge.
final class Studio: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKScriptMessageHandlerWithReply, NSWindowDelegate {
    var window:NSWindow!
    var web:WKWebView!
    let smoke=CommandLine.arguments.contains("--self-test")
    let appDir=Bundle.main.resourceURL!
    var loaded=false
    var writing=false
    var continuation=""
    var expires=Date.distantPast
    func applicationDidFinishLaunching(_ notification:Notification) {
        let cfg=WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        cfg.preferences.javaScriptCanOpenWindowsAutomatically=false
        cfg.userContentController.addScriptMessageHandler(self,contentWorld:.page,name:"studio")
        web=WKWebView(frame:.zero,configuration:cfg)
        web.navigationDelegate=self
        web.allowsLinkPreview=false
        window=NSWindow(contentRect:NSRect(x:0,y:0,width:1240,height:825),styleMask:[.closable,.resizable,.titled,.miniaturizable],backing:.buffered,defer:false)
        window.title="EverRec 24"
        window.setFrameAutosaveName(smoke ? "MemoryTestWindow" : "EverRec24Workspace")
        window.minSize=NSSize(width:880,height:630)
        window.contentView=web
        window.delegate=self
        window.center()
        if !smoke {window.makeKeyAndOrderFront(nil);NSApp.activate(ignoringOtherApps:true)}
        guard let html=try? String(contentsOf:appDir.appendingPathComponent("studio.html"),encoding:.utf8) else {exit(2)}
        web.loadHTMLString(html,baseURL:nil)
        if smoke {DispatchQueue.main.asyncAfter(deadline:.now()+12){exit(3)}}
    }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping (WKNavigationActionPolicy)->Void) {
        let allow = !loaded && action.targetFrame?.isMainFrame == true && action.request.url?.absoluteString=="about:blank"
        if allow {loaded=true}
        decisionHandler(allow ? .allow : .cancel)
    }
    func webView(_ webView:WKWebView,didFinish navigation:WKNavigation!) {
        if smoke {checkPage()}
    }
    func checkPage() {
        web.evaluateJavaScript("window.localPrefReady === true && !!document.getElementById('sampleHome') && document.querySelectorAll('#side .navItem').length === 4 && !!document.getElementById('nav-settings')") {v,_ in
            if v as? Bool == true {
                self.web.evaluateJavaScript("document.getElementById('sampleHome').click()") {_,_ in self.checkStrategy()}
                return
            }
            DispatchQueue.main.asyncAfter(deadline:.now()+0.25){self.checkPage()}
        }
    }
    func checkStrategy() {
        web.evaluateJavaScript("document.querySelectorAll('.noteRow').length===13 && !!document.querySelector('.noteTitle') && !!document.querySelector('#lang-zh')") {v,_ in
            if v as? Bool == true {self.checkSampleEdits();return}
            DispatchQueue.main.asyncAfter(deadline:.now()+0.2){self.checkStrategy()}
        }
    }
    func checkSampleEdits() {
        // In smoke mode the native bridge rejects every device request, even on a regression.
        let script = """
        const count = () => document.querySelectorAll('.noteRow').length
        const button = async id => {
            for (let n=0;n<50;n++) {
                const b=document.getElementById(id)
                if (b && !b.disabled && !b.closest('[inert]')) {
                    b.click()
                    await new Promise(r=>setTimeout(r,30))
                    return
                }
                await new Promise(r=>setTimeout(r,30))
            }
            throw Error(id)
        }
        await button('editMeetings')
        await button('tryMerge')
        if (!document.querySelector('#mergeVerdict.yes') || count()!==15) return false
        await button('applyEdit')
        if (count()!==14) return false
        await button('editMeetings')
        await button('tab-undo')
        await button('applyEdit')
        if (count()!==15) return false
        await button('editMeetings')
        await button('tab-split')
        await button('cutBack')
        await button('applyEdit')
        return count()===16
        """
        web.callAsyncJavaScript(script, arguments:[:], in:nil, in:.page) { result in
            if case .success(let ok) = result, ok as? Bool == true {
                print("WKWebView local library OK · sample merge, undo and split OK")
                exit(0)
            }
            exit(4)
        }
    }
    func userContentController(_ c:WKUserContentController,didReceive message:WKScriptMessage,replyHandler:@escaping (Any?,String?)->Void) {
        guard message.webView === web, message.frameInfo.isMainFrame, message.name=="studio",
              let req=message.body as? [String:Any], let op=req["op"] as? String,
              ["library","save","inspect","publish","privacy_draft","privacy_save","privacy_status","privacy_apply","enroll","search","ask","strategy_read","strategy_save","strategy_demo","view_read","view_save","memory_refresh","memory_clear","memory_open","memory_status","boundary_view","boundary_suggest","boundary_apply"].contains(op), !smoke || ["library","view_read","strategy_read","privacy_draft"].contains(op),
              let payload=try? JSONSerialization.data(withJSONObject:req),payload.count<=32768 else {replyHandler(nil,"invalid");return}
        let zh=req["ui"] as? String=="zh"
        let writes = ["publish","privacy_apply","enroll","memory_refresh","memory_clear","boundary_apply"].contains(op)
        if writes {
            guard !writing else {replyHandler(nil,"busy");return}
            let alert=NSAlert()
            var skip=false
            if op=="boundary_apply" {
                guard req["confirmed"] as? Bool==true, req["revision"] is String, req["base"] is String,
                      let kind=req["action"] as? String, ["merge","split","undo"].contains(kind)
                    else {replyHandler(nil,"invalid");return}
                let verbs = ["merge":zh ? "合并这两场会议？" : "Merge these meetings?",
                             "split":zh ? "在这里拆分会议？" : "Split this meeting here?",
                             "undo":zh ? "撤销这次分场修正？" : "Undo this edit?"]
                alert.messageText=verbs[kind]!
                alert.informativeText=zh ? "仅修改 Pocket 上的会议库。原始文件和同步设置会保留。" : "Only the library on Pocket changes. Original files and sync settings stay intact."
            } else if op=="memory_refresh" || op=="memory_clear" {
                guard req["confirmed"] as? Bool==true, let ver=req["revision"] as? String, let base=req["base"] as? String else {replyHandler(nil,"invalid");return}
                skip=op=="memory_refresh" && req["followup"] as? Bool==true && Date()<expires && continuation==base+"/"+ver
                if op=="memory_clear" {
                    alert.messageText=zh ? "清除 Pocket 上的记忆索引？" : "Clear the index on Pocket?"
                    alert.informativeText=zh ? "将移除索引和向量，保留原始会议及授权。" : "Remove the index and its vectors. Keep meeting files and permissions."
                } else {
                    alert.messageText=zh ? "在 Pocket 上索引已授权纪要？" : "Index approved notes on Pocket?"
                    alert.informativeText=zh ? "在设备上保留向量和词项散列。可在本批完成后停止。不会开启录音。" : "Store vectors and hashed terms on Pocket. You can stop after each batch. Recording stays unchanged."
                }
            } else if op=="privacy_apply" {
                guard let cfg=req["settings"] as? [String:Any],let days=cfg["days"] as? Int,let mode=cfg["share"] as? String,let kb=cfg["kb"] as? String else {replyHandler(nil,"invalid");return}
                let names=zh ? ["device":"仅设备","notes":"仅纪要","text":"纪要和逐字稿","full":"含原音","off":"关闭"] : ["device":"Pocket only","notes":"Notes only","text":"Notes and transcripts","full":"Include audio","off":"Off"]
                let retention=days<0 ? (zh ? "手动清理" : "Keep until removed") : days==0 ? (zh ? "整理后清除" : "Remove after processing") : "\(days) "+(zh ? "天" : "day(s)")
                alert.messageText=zh ? "确认更新 Pocket 的隐私规则？" : "Change privacy settings on Pocket?"
                alert.informativeText=(zh ? "传回 Mac" : "Transfer to Mac")+" · "+(names[mode] ?? mode)+"\n"+(zh ? "检索范围" : "Library")+" · "+(names[kb] ?? kb)+"\n"+(zh ? "新录音" : "New recordings")+" · "+retention
                alert.informativeText += zh ? "\n已有 Mac 副本不会删除。关闭资料库会清除索引。" : "\nExisting Mac copies stay in place. Turning the library off clears its index."
            } else if op=="enroll" {
                guard let scope=req["scope"] as? String,let mid=req["id"] as? String else {replyHandler(nil,"invalid");return}
                alert.messageText=scope=="off" ? (zh ? "撤销本次会议授权？" : "Remove meeting access?") : (zh ? "授权检索本次会议？" : "Allow access to this meeting?")
                let level=scope=="off" ? (zh ? "从检索和索引中移出，保留原文件。" : "Remove from search and the index. Keep the original files.") : scope=="text" ? (zh ? "纪要和逐字稿可传回 Mac。" : "Notes and transcript passages may be returned to this Mac.") : (zh ? "仅纪要可传回 Mac。" : "Only notes may be returned to this Mac.")
                alert.informativeText="\(mid.prefix(9)) · \(mid.suffix(6))\n\(level)"
            } else {
                guard let t=req["template"] as? [String:Any],let name=t["name"] as? String,let hash=req["sha"] as? String else {replyHandler(nil,"invalid");return}
                alert.messageText=zh ? "将「\(name)」设为 Pocket 的纪要模板？" : "Use “\(name)” on Pocket?"
                alert.informativeText=zh ? "版本 \(hash.prefix(10))。仅供之后的整理任务使用，不会开始录音。" : "Version \(hash.prefix(10)). For future notes only. This does not start recording."
            }
            continuation=""
            if !skip {
                alert.addButton(withTitle:zh ? "取消" : "Cancel")
                alert.addButton(withTitle:zh ? "确认" : "Confirm")
                guard alert.runModal() == .alertSecondButtonReturn else {replyHandler(["error":"cancel"],nil);return}
            }
            writing=true
        }
        let program=appDir.appendingPathComponent("studio.py").path
        DispatchQueue.global(qos:.userInitiated).async {
            let p=Process(),input=Pipe(),output=Pipe()
            p.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
            p.arguments=["-IB",program]
            p.standardInput=input;p.standardOutput=output;p.standardError=FileHandle.nullDevice
            var value:Any?
            do {
                try p.run()
                try input.fileHandleForWriting.write(contentsOf:payload)
                try input.fileHandleForWriting.close()
                let data=output.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                if p.terminationStatus==0 {value=try JSONSerialization.jsonObject(with:data)}
            } catch {}
            let response=value
            DispatchQueue.main.async {
                if writes {self.writing=false}
                if op=="memory_refresh", let r=response as? [String:Any],r["error"]==nil,let info=r["memory"] as? [String:Any], let rev=info["revision"] as? String,let base=req["base"] as? String,let pending=info["pending"] as? Int,pending>0 {
                    self.continuation=base+"/"+rev
                    self.expires=Date().addingTimeInterval(30)
                }
                replyHandler(response ?? ["error":"unavailable"],nil)
            }
        }
    }
    func windowShouldClose(_ sender:NSWindow)->Bool {return !writing}
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool {return true}
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply {writing ? .terminateCancel : .terminateNow}
}
let app=NSApplication.shared
let controller=Studio()
app.setActivationPolicy(controller.smoke ? .accessory : .regular)
app.delegate=controller
let menu=NSMenu()
func submenu(_ label:String, _ items:[(String,Selector,String)]) {
    let entry=NSMenuItem();menu.addItem(entry)
    let sub=NSMenu(title:label);entry.submenu=sub
    for (title,selector,key) in items {sub.addItem(withTitle:title,action:selector,keyEquivalent:key)}
}
submenu("EverRec 24",[("Quit EverRec 24",#selector(NSApplication.terminate(_:)),"q")])
submenu("Edit",[("Undo",Selector(("undo:")),"z"),("Cut",#selector(NSText.cut(_:)),"x"),("Copy",#selector(NSText.copy(_:)),"c"),("Paste",#selector(NSText.paste(_:)),"v"),("Select All",#selector(NSText.selectAll(_:)),"a")])
app.mainMenu=menu
app.run()
