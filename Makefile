buildroot = /
docdir = /usr/share/doc/packages
python_version = 3
python_lookup_name = python$(python_version)
python = $(shell which $(python_lookup_name))
sc_disable = SC1091,SC1090,SC2001,SC2174,SC1117,SC2048,SC2004,SC2317,SC2329

LC = LC_MESSAGES

boxbuild_dir = tools/kiwi-boxbuild
# Source locator plugins maintained in the kiwi source tree,
# the python package name is the project name with underscores
source_locator_plugins = kiwi-source-locator-obs-plugin
# Select dependency versions which are compatible with the
# rust-version of kiwi-boxbuild when the Cargo.lock is created
boxbuild_cargo = CARGO_RESOLVER_INCOMPATIBLE_RUST_VERSIONS=fallback cargo

version := $(shell \
    $(python) -c \
    'from kiwi.version import __version__; print(__version__)'\
)

install_dracut:
	for dracut in dracut/modules.d/*; do \
		${MAKE} -C $$dracut install ;\
	done

install_package_docs:
	install -d -m 755 ${buildroot}${docdir}/python-kiwi
	install -m 644 LICENSE \
		${buildroot}${docdir}/python-kiwi/LICENSE
	install -m 644 README.rst \
		${buildroot}${docdir}/python-kiwi/README

boxbuild:
	# compile kiwi-boxbuild, calls kiwi-ng system boxbuild in the
	# boxbuild runtime container and only requires podman on the host.
	# If present, the vendored crates are used, see boxbuild_vendor
	cd ${boxbuild_dir} && ${boxbuild_cargo} build --release

install_boxbuild:
	install -d -m 755 ${buildroot}usr/bin
	install -m 755 ${boxbuild_dir}/target/release/kiwi-boxbuild \
		${buildroot}usr/bin/kiwi-boxbuild
	install -d -m 755 ${buildroot}usr/share/bash-completion/completions
	install -m 644 ${boxbuild_dir}/completion/kiwi-boxbuild \
		${buildroot}usr/share/bash-completion/completions/kiwi-boxbuild

boxbuild_test:
	cd ${boxbuild_dir} && ${boxbuild_cargo} test

boxbuild_vendor:
	# provide the crates kiwi-boxbuild depends on along with the
	# Cargo.lock as tarball, such that kiwi-boxbuild compiles
	# offline, e.g in the Open Build Service
	rm -rf dist/kiwi-boxbuild-vendor
	mkdir -p dist/kiwi-boxbuild-vendor/.cargo
	cd ${boxbuild_dir} && ${boxbuild_cargo} vendor --quiet \
		../../dist/kiwi-boxbuild-vendor/vendor > /dev/null
	cp ${boxbuild_dir}/Cargo.lock dist/kiwi-boxbuild-vendor
	cp package/kiwi-boxbuild-cargo-config \
		dist/kiwi-boxbuild-vendor/.cargo/config.toml
	tar -C dist/kiwi-boxbuild-vendor -czf dist/kiwi-boxbuild-vendor.tar.gz \
		vendor Cargo.lock .cargo
	rm -rf dist/kiwi-boxbuild-vendor

install:
	# apart from python sources there are also
	# the manual pages and the completion
	# Note: These information will be missing when installed from pip
	# manual pages
	install -d -m 755 ${buildroot}usr/share/man/man8
	for man in doc/build/man/*.8; do \
		install -m 644 $$man ${buildroot}usr/share/man/man8 ;\
	done
	# completion
	install -d -m 755 ${buildroot}usr/share/bash-completion/completions
	install -m 644 completions/bash-completion \
		${buildroot}usr/share/bash-completion/completions/kiwi-ng
	# kiwi default configuration
	install -d -m 755 ${buildroot}usr/share/kiwi
	install -d -m 755 ${buildroot}usr/share/kiwi/kiwi.yml.d
	install -d -m 755 ${buildroot}etc/kiwi.yml.d
	install -m 644 kiwi.yml ${buildroot}usr/share/kiwi/kiwi.yml.example
	# plugin config directories and the example config files of
	# the plugins maintained in the kiwi source tree
	install -d -m 755 ${buildroot}usr/share/kiwi/plugins
	install -d -m 755 ${buildroot}etc/kiwi/plugins
	for plugin in ${source_locator_plugins}; do \
		install -m 644 plugins/$$plugin/$$plugin.yml \
			${buildroot}usr/share/kiwi/plugins/$$plugin.yml.example ;\
	done
	# kiwi old XSL stylesheets for upgrade
	cp -a helper/xsl_to_v74 ${buildroot}usr/share/kiwi/

kiwi/schema/kiwi.rng: kiwi/schema/kiwi.rnc
	# whenever the schema is changed this target will convert
	# the short form of the RelaxNG schema to the format used
	# in code and auto generates the python data structures
	@type -p trang &>/dev/null || \
		(echo "ERROR: trang not found in path: $(PATH)"; exit 1)
	trang -I rnc -O rng kiwi/schema/kiwi.rnc kiwi/schema/kiwi.rng
	# XML parser code is auto generated from schema using generateDS
	# http://pythonhosted.org/generateDS
	# ---
	# a) modify arch-name xsd:token pattern to be generic because
	#    generateDS translates the regular expression into another
	#    expression which is different and wrong compared to the
	#    expression in the schema
	cat kiwi/schema/kiwi.rnc | sed -e \
		s'@arch-name = xsd:token.*@arch-name = xsd:token {pattern = ".*"}@' >\
		kiwi/schema/kiwi_modified_for_generateDS.rnc
	# convert schema rnc format into xsd format and call generateDS
	trang -I rnc -O xsd kiwi/schema/kiwi_modified_for_generateDS.rnc \
		kiwi/schema/kiwi_for_generateDS.xsd
	generateDS.py -f --external-encoding='utf-8' --no-dates --no-warnings \
		-o kiwi/xml_parse.py kiwi/schema/kiwi_for_generateDS.xsd
	rm kiwi/schema/kiwi_for_generateDS.xsd
	rm kiwi/schema/kiwi_modified_for_generateDS.rnc

obs_test_status:
	./.obs_test_status

valid:
	for i in `find build-tests test kiwi -name *.xml -o -name *.kiwi`; do \
		if [ ! -L $$i ];then \
			xsltproc -o $$i.converted kiwi/xsl/master.xsl $$i && \
			mv $$i.converted $$i ;\
		fi \
	done

setup:
	poetry install --all-extras

docs: setup
	poetry run make -C doc man html

ghpages: setup
	poetry run sphinx-build doc/source doc/build

test_scripts: setup
	poetry run bash -c 'pushd test/scripts && sudo pytest -s -vv'

check: setup
	# shell code checks
	find build-tests -name config.sh | xargs shellcheck
	bash -c 'shellcheck -e ${sc_disable} dracut/modules.d/*/*.sh -s bash'
	bash -c 'shellcheck -e ${sc_disable} kiwi/config/functions.sh -s bash'
	bash -c 'shellcheck -e ${sc_disable} boxes/*/*.sh -s bash'
	bash -c 'shellcheck -e ${sc_disable} boxes/images.sh -s bash'
	bash -c 'shellcheck build-tests.sh'
	bash -c 'shellcheck -s bash ${boxbuild_dir}/completion/kiwi-boxbuild'
	# python flake tests
	poetry run flake8 --statistics -j auto --count kiwi
	poetry run flake8 --statistics -j auto --count test/unit
	poetry run flake8 --statistics -j auto --count test/scripts
	poetry run flake8 --statistics -j auto --count plugins

test: setup
	# python static code checks
	poetry run mypy kiwi
	for plugin in ${source_locator_plugins}; do \
		poetry run mypy plugins/$$plugin/$$(echo $$plugin | tr - _) || exit 1; \
	done
	# unit tests
	poetry run bash -c 'pushd test/unit && pytest -n auto \
		--doctest-modules --no-cov-on-fail --cov=kiwi \
		--cov-report=term-missing --cov-fail-under=100 \
		--cov-config .coveragerc'
	# unit tests of the plugins maintained in the kiwi source tree
	for plugin in ${source_locator_plugins}; do \
		poetry run bash -c "pushd plugins/$$plugin && pytest \
			--no-cov-on-fail --cov=$$(echo $$plugin | tr - _) \
			--cov-report=term-missing --cov-fail-under=100" || exit 1; \
	done

black: setup
	poetry run black \
		--skip-string-normalization \
		--line-length 80 kiwi test/unit/ plugins/

build: clean check test boxbuild_test
	# build the sdist source tarball
	poetry build --format=sdist
	# provide rpm source tarball
	mv dist/kiwi-${version}.tar.gz dist/python-kiwi.tar.gz
	# update rpm changelog using reference file
	helper/update_changelog.py --since package/python-kiwi.changes --fix > \
		dist/python-kiwi.changes
	helper/update_changelog.py --file package/python-kiwi.changes >> \
		dist/python-kiwi.changes
	# update package version in spec file
	cat package/python-kiwi-spec-template | sed -e s'@%%VERSION@${version}@' \
		> dist/python-kiwi.spec
	# update package version in PKGBUILD file
	md5sums=$$(md5sum dist/python-kiwi.tar.gz | cut -d" " -f1); \
	cat package/python-kiwi-pkgbuild-template | sed \
		-e s'@%%VERSION@${version}@' \
		-e s"@%%MD5SUM@$${md5sums}@" > dist/PKGBUILD
	# provide rpm rpmlintrc
	cp package/python-kiwi-rpmlintrc dist
	# provide additional source files
	cp package/systemd-tmpfiles-for-suse.conf dist
	# provide vendored crates of kiwi-boxbuild
	${MAKE} boxbuild_vendor

prepare_for_pypi: clean setup
	# documentation render and tests
	poetry run make -C doc man
	# sdist tarball, the actual publishing happens via the
	# ci-publish-to-pypi.yml github action
	poetry build --format=sdist
	# sdist tarball and wheel of the source locator plugins
	# maintained in the kiwi source tree, published along with
	# kiwi which requires them
	for plugin in ${source_locator_plugins}; do \
		(cd plugins/$$plugin && rm -rf dist && poetry build) || exit 1; \
		mv plugins/$$plugin/dist/* dist/ || exit 1; \
		rmdir plugins/$$plugin/dist || exit 1; \
	done

clean:
	rm -rf dist
	rm -rf ${boxbuild_dir}/target
	rm -rf doc/build
	rm -rf doc/dist
