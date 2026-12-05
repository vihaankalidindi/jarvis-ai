on run argv
    if (count of argv) is not 2 then error "Supply a recipient and message."
    set recipientAddress to item 1 of argv
    set messageBody to item 2 of argv
    tell application "Messages"
        set imessageAccount to first account whose service type is iMessage
        set recipientParticipant to participant recipientAddress of imessageAccount
        send messageBody to recipientParticipant
    end tell
end run
