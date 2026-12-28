import sublime, sublime_plugin
import threading
import unicodedata

class StatusAnimation:
	animation = [ "...  ", " ... ", "  ...", " ... "]

	animationPos = 0
	stopFlag = False
	view = None
	key = None
	updateLock = threading.RLock()

	def updateAnimation(self):
		if (self.stopFlag):
			self.view = None
			self.key = None
		else:
			with self.updateLock:
				if (self.stopFlag == False):
					self.view.set_status(self.key, self.prefix + self.animation[self.animationPos])
			self.animationPos += 1
			if (self.animationPos >= len(self.animation)): self.animationPos = 0
			sublime.set_timeout(self.updateAnimation, 500)

	def start(self, view, prefix, delay, key):
		# Show the first animation step and wait for the given time before starting the animation
		view.set_status(key, prefix + self.animation[0])

		self.animationPos = 1
		self.stopFlag = False
		self.view = view
		self.key = key
		self.prefix = prefix
		sublime.set_timeout(self.updateAnimation, delay)

	def stop(self):
		with self.updateLock:
			self.stopFlag = True
			self.view.erase_status(self.key)

class LogView:
	regionStyles = {
		"fill": 0,
		"outline": sublime.DRAW_NO_FILL,
		"underline": sublime.DRAW_NO_FILL | sublime.DRAW_NO_OUTLINE | sublime.DRAW_SOLID_UNDERLINE,
		"none": sublime.DRAW_NO_FILL | sublime.DRAW_NO_OUTLINE
	}

	regexPrefix = "(?<![\\w])("
	regexSuffix = ")(?![\\w])"

	def highlight(self, view, regex, regionName, scope, icon, regionFlags):
		if (regex == "") or (regex == None):
			return []

		foundRegions = view.find_all(regex, sublime.IGNORECASE, None, None)
		numFoundRegions = len(foundRegions)

		if (numFoundRegions > 0):
			# Expand all regions to match the whole line and mark the line with the given scpe
			for i in range(0, numFoundRegions):
				foundRegions[i] = view.line(foundRegions[i])
			view.add_regions(regionName, foundRegions, scope, "Packages/LogView/" + icon + ".png", regionFlags);

		return foundRegions

	def markupView(self, view, statusAnimation):
		settings = sublime.load_settings("logview.sublime-settings")

		errorRegex = settings.get("error_filter", "error|fail|exception")
		errorScope = settings.get("error_scope", "markup.deleted")
		errorStatusCaption = settings.get("error_status_caption", "Errors")
		warningRegex = settings.get("warning_filter", "warning|not found|defer(ed)?")
		warningScope = settings.get("warning_scope", "markup.changed")
		warningStatusCaption = settings.get("warning_status_caption", "Warnings")
		markRegex = settings.get("mark_filter", "start(ing|ed)?|quit|end|shut(ting)? down")
		markScope = settings.get("mark_scope", "markup.inserted")
		markStatusCaption = settings.get("mark_status_caption", "Marks")
		highlighStyle = settings.get("highlight_style", "underline")
		autoMatchWords = settings.get("auto_match_words", True)

		# If auto_match_words is set to true, extend the regular expressions with lookarounds to only match words.
		if (autoMatchWords):
			errorRegex = self.regexPrefix + errorRegex + self.regexSuffix
			warningRegex = self.regexPrefix + warningRegex + self.regexSuffix
			markRegex = self.regexPrefix + markRegex + self.regexSuffix

		# Determin the falgs to set on the region for correct highlighting
		if (highlighStyle in self.regionStyles):
			regionFlags = self.regionStyles[highlighStyle]
		else:
			regionFlags = self.regionStyles["outline"]

		foundRegions = self.highlight(view, markRegex, "logfile.marks", markScope, "mark", regionFlags)
		view.set_status("logview.2", markStatusCaption + " " + str(len(foundRegions)))
		bookmarks = foundRegions
		foundRegions = self.highlight(view, warningRegex, "logfile.warnings", warningScope, "warning", regionFlags)
		view.set_status("logview.1", warningStatusCaption + " " + str(len(foundRegions)))
		bookmarks += foundRegions
		foundRegions = self.highlight(view, errorRegex, "logfile.errors", errorScope, "error", regionFlags)
		view.set_status("logview.0", errorStatusCaption + " " + str(len(foundRegions)))
		bookmarks += foundRegions
		del foundRegions

		# Set a bookmark for each region
		view.add_regions("bookmarks", bookmarks, "bookmarks", "", sublime.HIDDEN);
		del bookmarks

		# Stop the animation
		statusAnimation.stop()
		statusAnimation = None

		# Set the final message
		sublime.status_message("")

	# Called to prepare the view:
	# Makes it read only and applies the highlighting
	def prepareView(self, view):
		view.set_read_only(True)
		view.set_status("logview", "read-only")

		# Set a temporary message
		statusAnimation = StatusAnimation()
		statusAnimation.start(view, "Parsing", 2000, "0")
		#sublime.status_message("Processing log...")

		# Do the markup processing in its own thread.
		threading.Thread(target = self.markupView, daemon = True, args=[view, statusAnimation], kwargs={}).start()

	# Called to remove the preparations from the log file and turn it into a normal view.
	def unprepareView(self, view):
		view.set_read_only(False)
		view.erase_status("logview")
		view.erase_status("logview.0")
		view.erase_status("logview.1")
		view.erase_status("logview.2")
		view.erase_regions("logfile.errors")
		view.erase_regions("logfile.warnings")
		view.erase_regions("logfile.marks")
		view.erase_regions("bookmarks")

class EventListener(LogView, sublime_plugin.EventListener):
	def watch_syntax(self, view):
		settings = view.settings()
		key = "logview.syntax"
		syntax = "Packages/LogView/logview.tmLanguage"
		active = False

		def update():
			nonlocal active
			is_log = settings.get("syntax") == syntax
			if active == is_log:
				return
			active = is_log
			if active:
				self.prepareView(view)
			else:
				self.unprepareView(view)

		# Syntax may change without a set_file_type command in Sublime Text 4.
		settings.clear_on_change(key)
		settings.add_on_change(key, update)
		update()

	def on_load(self, view):
		self.watch_syntax(view)

	def on_new(self, view):
		self.watch_syntax(view)

	def on_clone(self, view):
		self.watch_syntax(view)

	def on_close(self, view):
		view.settings().clear_on_change("logview.syntax")

class LogViewRescan(LogView, sublime_plugin.TextCommand):
	def run(self, edit):
		if (self.view.settings().get('syntax') == "Packages/LogView/logview.tmLanguage"):
			self.unprepareView(self.view)
			self.prepareView(self.view)

	def is_enabled(self):
		return self.view.settings().get('syntax') == "Packages/LogView/logview.tmLanguage"
